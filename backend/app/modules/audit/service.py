"""Append-only audit trail (docs/module-interfaces.md §3.12). Called in the caller's transaction."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, default=str)


async def record(
    session: AsyncSession,
    *,
    actor_user_id: UUID | None,
    action: str,
    target_type: str | None = None,
    target_id: UUID | None = None,
    before: Any = None,
    after: Any = None,
    actor_kind: str = "human",
    request_id: str | None = None,
    ip: str | None = None,
) -> None:
    await session.execute(
        text(
            "INSERT INTO audit_log (id, actor_user_id, actor_kind, action, target_type, target_id,"
            " before, after, ip, request_id) VALUES (:id, :actor, :kind, :action, :target_type,"
            " :target_id, CAST(:before AS jsonb), CAST(:after AS jsonb), CAST(:ip AS inet),"
            " :request_id)"
        ),
        {
            "id": uuid7(),
            "actor": actor_user_id,
            "kind": actor_kind,
            "action": action,
            "target_type": target_type,
            "target_id": target_id,
            "before": _json(before),
            "after": _json(after),
            "ip": ip,
            "request_id": request_id,
        },
    )
