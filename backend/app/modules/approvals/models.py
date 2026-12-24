"""Approvals module tables (docs/database.md §3.8, task §5.8, docs/security.md §5).

The requester can never approve (CHECK plus service rule). Approvals expire after 14 days; the
worker may only move a stale ``pending`` row to ``expired`` (trigger
``app.enforce_worker_expiry_only``, ADR-024).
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
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

APPROVAL_MODES = ("automatic", "single", "two_person")
APPROVAL_STATUSES = ("pending", "approved", "rejected", "expired")


class ApprovalPolicy(BaseModel):
    """Who approves an operation (Q-02). Seeded; changed as data."""

    __tablename__ = "approval_policies"
    __table_args__ = (
        CheckConstraint("operation ~ '^[a-z][a-z_]*\\.[a-z][a-z_]*$'", name="operation_format"),
        CheckConstraint(sql_in("mode", APPROVAL_MODES), name="mode"),
        CheckConstraint(
            "(mode = 'automatic') = (approver_permission IS NULL)",
            name="approver_matches_mode",
        ),
        CheckConstraint(
            "(mode = 'automatic' AND min_approvers = 0) "
            "OR (mode <> 'automatic' AND min_approvers >= 1)",
            name="min_approvers_matches_mode",
        ),
    )

    operation: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    approver_permission: Mapped[str | None] = mapped_column(
        ForeignKey("permissions.code"), index=True
    )
    min_approvers: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    notify_roles: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    description: Mapped[str | None] = mapped_column(Text)


class Approval(BaseModel):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(sql_in("status", APPROVAL_STATUSES), name="status"),
        # docs/database.md §4 rule 6: the requester can never approve their own request.
        CheckConstraint(
            "decided_by IS NULL OR decided_by <> requested_by", name="requester_not_approver"
        ),
        CheckConstraint("status <> 'expired' OR decided_by IS NULL", name="expired_undecided"),
        CheckConstraint(
            "(status IN ('approved', 'rejected')) = "
            "(decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_matches_status",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_is_object"),
        Index(None, "status", "expires_at"),
        Index(None, "target_type", "target_id"),
    )

    operation: Mapped[str] = mapped_column(
        ForeignKey("approval_policies.operation"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[UUID | None] = mapped_column()
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    # docs/security.md §5: approvals expire after 14 days.
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now() + interval '14 days'")
    )
