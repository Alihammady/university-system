"""Requests module tables (docs/database.md §3.8, task §5.8, requirements §3.6).

Each request type follows a configurable route (``request_routes``): Registrar first, with a
Department Head step where academic judgement is needed.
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

REQUEST_TYPES = (
    "course_withdrawal",
    "late_add_drop",
    "prerequisite_waiver",
    "incomplete_grade",
    "grade_review",
    "general",
)
REQUEST_STATUSES = (
    "submitted",
    "in_review",
    "needs_information",
    "approved",
    "rejected",
    "withdrawn",
)
STEP_DECISIONS = ("approve", "reject", "return_for_information", "forward")


class AcademicRequest(BaseModel):
    __tablename__ = "academic_requests"
    __table_args__ = (
        CheckConstraint(sql_in("type", REQUEST_TYPES), name="type"),
        CheckConstraint(sql_in("status", REQUEST_STATUSES), name="status"),
        CheckConstraint("current_step >= 1", name="current_step_positive"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_is_object"),
        Index(None, "student_user_id", "status"),
        Index(None, "status", "type"),
    )

    student_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="submitted")
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class RequestStep(BaseModel):
    __tablename__ = "request_steps"
    __table_args__ = (
        UniqueConstraint("request_id", "step_no"),
        CheckConstraint("step_no >= 1", name="step_no_positive"),
        CheckConstraint(
            f"decision IS NULL OR {sql_in('decision', STEP_DECISIONS)}", name="decision"
        ),
        CheckConstraint("(decision IS NULL) = (decided_at IS NULL)", name="decided_at_matches"),
        Index(None, "assignee_role", "decided_at"),
    )

    request_id: Mapped[UUID] = mapped_column(ForeignKey("academic_requests.id"), nullable=False)
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    assignee_role: Mapped[str] = mapped_column(
        ForeignKey("roles.code"), nullable=False, server_default="registrar"
    )
    assignee_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    decision: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RequestRoute(BaseModel):
    """The configurable route per request type (seeded; edited as data)."""

    __tablename__ = "request_routes"
    __table_args__ = (
        UniqueConstraint("request_type", "step_no"),
        CheckConstraint(sql_in("request_type", REQUEST_TYPES), name="request_type"),
        CheckConstraint("step_no >= 1", name="step_no_positive"),
    )

    request_type: Mapped[str] = mapped_column(Text, nullable=False)
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    assignee_role: Mapped[str] = mapped_column(ForeignKey("roles.code"), nullable=False, index=True)
