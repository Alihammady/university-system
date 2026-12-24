"""Shared HTTP helpers: cursor pagination and ``Idempotency-Key`` handling (ADR-020)."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import Query, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db.base import uuid7
from app.core.errors import ApiError

MAX_LIMIT = 100


def encode_cursor(values: list[Any]) -> str:
    raw = json.dumps(jsonable_encoder(values)).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> list[Any] | None:
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (ValueError, json.JSONDecodeError) as exc:
        raise ApiError(400, "invalid_cursor") from exc
    if not isinstance(values, list):
        raise ApiError(400, "invalid_cursor")
    return values


class PageParams:
    def __init__(
        self,
        cursor: str | None = Query(None, description="Opaque cursor from `next_cursor`."),
        limit: int = Query(25, ge=1, le=MAX_LIMIT),
    ) -> None:
        self.cursor = cursor
        self.limit = limit
        self.after = decode_cursor(cursor)


def page(rows: list[dict[str, Any]], params: PageParams, key: tuple[str, ...]) -> dict[str, Any]:
    """Build a page from ``limit + 1`` fetched rows ordered by ``key``."""
    has_more = len(rows) > params.limit
    items = rows[: params.limit]
    next_cursor = encode_cursor([items[-1][k] for k in key]) if has_more and items else None
    return {"items": items, "next_cursor": next_cursor}


def keyset_uuid(params: PageParams) -> UUID | None:
    """Decode a single-UUID cursor (lists ordered by UUIDv7 id)."""
    if params.after is None:
        return None
    try:
        return UUID(str(params.after[0]))
    except (ValueError, IndexError) as exc:
        raise ApiError(400, "invalid_cursor") from exc


class Idempotency:
    """Stored responses for ``Idempotency-Key`` (``idempotency_keys``, 24 hours per user).

    An expired key may be reused.

    The key row is inserted in the request's own transaction. A concurrent duplicate blocks on
    the unique index until the first request commits, then receives the stored response.
    """

    def __init__(self, session: AsyncSession, user_id: UUID, request: Request, body: Any) -> None:
        self.session = session
        self.user_id = user_id
        self.key = request.headers.get("idempotency-key", "").strip()
        self.endpoint = f"{request.method} {request.url.path}"
        payload = json.dumps(jsonable_encoder(body), sort_keys=True).encode()
        self.request_hash = hashlib.sha256(payload).hexdigest()
        self.row_id: UUID | None = None

    async def replay(self) -> tuple[int, Any] | None:
        if not self.key or len(self.key) > 255:
            raise ApiError(400, "idempotency_key_required")
        expires = datetime.now(UTC) + timedelta(hours=get_settings().idempotency_ttl_hours)
        inserted = await self.session.scalar(
            text(
                "INSERT INTO idempotency_keys (id, user_id, key, endpoint, request_hash, "
                "expires_at) VALUES (:id, :user, :key, :endpoint, :hash, :expires) "
                "ON CONFLICT (user_id, key) DO UPDATE SET endpoint = EXCLUDED.endpoint, "
                "request_hash = EXCLUDED.request_hash, response_status = NULL, "
                "response_body = NULL, expires_at = EXCLUDED.expires_at "
                "WHERE idempotency_keys.expires_at < now() RETURNING id"
            ),
            {
                "id": uuid7(),
                "user": self.user_id,
                "key": self.key,
                "endpoint": self.endpoint,
                "hash": self.request_hash,
                "expires": expires,
            },
        )
        if inserted is not None:
            self.row_id = inserted
            return None
        stored = (
            await self.session.execute(
                text(
                    "SELECT endpoint, request_hash, response_status, response_body "
                    "FROM idempotency_keys WHERE user_id = :user AND key = :key"
                ),
                {"user": self.user_id, "key": self.key},
            )
        ).one()
        if stored.endpoint != self.endpoint or stored.request_hash != self.request_hash:
            raise ApiError(422, "idempotency_key_reused")
        if stored.response_status is None:
            raise ApiError(409, "idempotency_in_progress")
        return stored.response_status, stored.response_body

    async def store(self, status: int, body: Any) -> Any:
        encoded = jsonable_encoder(body)
        if self.row_id is not None:
            await self.session.execute(
                text(
                    "UPDATE idempotency_keys SET response_status = :status, "
                    "response_body = CAST(:body AS jsonb) WHERE id = :id"
                ),
                {"status": status, "body": json.dumps(encoded), "id": self.row_id},
            )
        return encoded
