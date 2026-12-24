"""In-app notifications (docs/module-interfaces.md §3.13)."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7


async def notify(session: AsyncSession, user_id: UUID, type_: str, payload: dict[str, Any]) -> None:
    await session.execute(
        text(
            "INSERT INTO notifications (id, user_id, type, payload) "
            "VALUES (:id, :user, :type, CAST(:payload AS jsonb))"
        ),
        {
            "id": uuid7(),
            "user": user_id,
            "type": type_,
            "payload": json.dumps(payload, default=str),
        },
    )


async def notify_role(
    session: AsyncSession, role: str, type_: str, payload: dict[str, Any]
) -> None:
    users = (
        await session.execute(
            text(
                "SELECT DISTINCT ur.user_id FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
                "WHERE r.code = :role"
            ),
            {"role": role},
        )
    ).scalars()
    for user_id in users:
        await notify(session, user_id, type_, payload)


async def list_for(session: AsyncSession, user_id: UUID, limit: int = 50) -> list[dict]:
    rows = await session.execute(
        text(
            "SELECT id, type, payload, read_at, created_at FROM notifications "
            "WHERE user_id = :user ORDER BY created_at DESC LIMIT :limit"
        ),
        {"user": user_id, "limit": limit},
    )
    return [dict(row._mapping) for row in rows]


async def mark_read(session: AsyncSession, user_id: UUID, notification_id: UUID | None) -> None:
    await session.execute(
        text(
            "UPDATE notifications SET read_at = now() WHERE user_id = :user AND read_at IS NULL "
            "AND (CAST(:id AS uuid) IS NULL OR id = :id)"
        ),
        {"user": user_id, "id": notification_id},
    )
