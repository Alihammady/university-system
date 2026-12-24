"""Write domain events to the transactional outbox (ADR-021, task §6)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7
from app.core.events import EVENT_TYPES
from app.modules.notifications.models import OutboxEvent


def add_event(
    session: AsyncSession,
    event_type: str,
    aggregate: tuple[str, UUID | None],
    payload: dict[str, Any],
    *,
    actor_id: UUID | None = None,
    trace_id: str | None = None,
) -> UUID:
    """Add an event to the current transaction and return its ``event_id``.

    Never flushes or commits: the event is written with the caller's change, or not at all.
    The payload always carries ``event_id``, ``occurred_at`` (UTC), ``actor_id`` and
    ``trace_id`` (docs/module-interfaces.md §4).
    """
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event type: {event_type!r}")
    aggregate_type, aggregate_id = aggregate
    event_id = uuid7()
    occurred_at = datetime.now(UTC)
    envelope = {
        **payload,
        "event_id": str(event_id),
        "occurred_at": occurred_at.isoformat(),
        "actor_id": str(actor_id) if actor_id else None,
        "trace_id": trace_id,
    }
    session.add(
        OutboxEvent(
            id=uuid7(),
            event_id=event_id,
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload=envelope,
            occurred_at=occurred_at,
            trace_id=trace_id,
        )
    )
    return event_id
