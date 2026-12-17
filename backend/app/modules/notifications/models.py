"""Notifications, the transactional outbox, outbox receipts and idempotency keys.

Sources: docs/database.md §3.9, task §5.9, §5.10 and §6, ADR-020, ADR-021. The outbox is the
only background-work mechanism (ADR-005 deferred: no jobs table). app_api may only INSERT into
``outbox``; the worker claims rows with ``FOR UPDATE SKIP LOCKED`` and records each consumer
run in ``outbox_receipts`` so consumers are idempotent by ``event_id``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import AuditColumns, BaseModel


class Notification(BaseModel):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("type ~ '^[a-z][a-z_]*(\\.[a-z][a-z_]*)*$'", name="type_format"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_is_object"),
        Index(None, "user_id", "read_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutboxEvent(BaseModel):
    """A domain event written in the same transaction as the change it describes."""

    __tablename__ = "outbox"
    __table_args__ = (
        CheckConstraint("event_type ~ '^[A-Z][A-Za-z]*$'", name="event_type_format"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_is_object"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index(
            "ix_outbox_pending_available_at",
            "available_at",
            postgresql_where=text("processed_at IS NULL"),
        ),
    )
    # app_api has INSERT but not SELECT on outbox: never read server defaults back after INSERT.
    __mapper_args__ = {"eager_defaults": False}

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    aggregate_type: Mapped[str] = mapped_column(Text, nullable=False)
    aggregate_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    trace_id: Mapped[str | None] = mapped_column(Text)
    # Processing columns: the only ones app_worker may update (task §4.2).
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutboxReceipt(AuditColumns):
    """One row per (consumer, event): a consumer runs at most once per event."""

    __tablename__ = "outbox_receipts"
    __table_args__ = (CheckConstraint("consumer ~ '^[a-z][a-z_.]*$'", name="consumer_format"),)

    consumer: Mapped[str] = mapped_column(Text, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class IdempotencyKey(BaseModel):
    """``Idempotency-Key`` store (ADR-020): kept 24 hours; a repeat returns the stored response."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "key"),
        CheckConstraint("length(key) BETWEEN 1 AND 255", name="key_length"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="request_hash_format"),
        CheckConstraint(
            "response_status IS NULL OR response_status BETWEEN 100 AND 599",
            name="response_status_range",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    key: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False)  # SHA-256 of the body
    # NULL while the first request is still running.
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[Any | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        server_default=text("now() + interval '24 hours'"),
    )
