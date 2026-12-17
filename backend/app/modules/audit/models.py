"""The audit log (docs/database.md §3.9, task §5.9, ADR-024).

Append-only: app_api may INSERT and SELECT, app_worker may only INSERT, and a trigger rejects
UPDATE and DELETE for every role except app_migrator. Partitioned by month on ``occurred_at``;
``app.create_audit_partition(date)`` (EXECUTE for app_worker only) adds a month.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Text, Uuid, text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

ACTOR_KINDS = ("human", "agent_assisted", "system")

# Monthly partitions are named audit_log_YYYY_MM. They are created at runtime, so Alembic
# ignores them (alembic/env.py) and the schema tests skip partitions.
AUDIT_PARTITION_NAME = re.compile(r"^audit_log_\d{4}_\d{2}$")


class AuditLog(BaseModel):
    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(sql_in("actor_kind", ACTOR_KINDS), name="actor_kind"),
        CheckConstraint("action ~ '^[a-z][a-z_]*(\\.[a-z][a-z_]*)+$'", name="action_format"),
        Index(None, "target_type", "target_id", "occurred_at"),
        Index(None, "actor_user_id", "occurred_at"),
        {"postgresql_partition_by": "RANGE (occurred_at)"},
    )

    # The partition key must be part of the primary key.
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=text("now()")
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_kind: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)  # for example grade.publish
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    before: Mapped[Any | None] = mapped_column(JSONB)
    after: Mapped[Any | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[str | None] = mapped_column(Text)
    agent_task_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
