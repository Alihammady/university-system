"""Registration module tables: enrollments, waitlist entries and registration holds.

Source: docs/database.md §3.5 and docs/tasks/phase-3-database-codex.md §5.5. Only the Core API
writes these tables; the worker has no access except SELECT on enrollments (ADR-024, task §4.2).
Seats are counted under ``SELECT ... FOR UPDATE`` on the section (Phase 7); the CHECK on
``sections.enrolled_count`` is the database backstop.
"""

from __future__ import annotations

from datetime import datetime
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

ENROLLMENT_STATUSES = ("enrolled", "dropped", "withdrawn", "completed")
ENROLLMENT_SOURCES = ("self", "admin", "override")
WAITLIST_STATUSES = ("active", "promoted", "cancelled")


class Enrollment(BaseModel):
    """A student in a section. Scores, attendance and grades hang off it."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_user_id", "section_id"),
        Index(None, "student_user_id", "status"),
        Index(None, "section_id", "status"),
        CheckConstraint(sql_in("status", ENROLLMENT_STATUSES), name="status"),
        CheckConstraint(sql_in("source", ENROLLMENT_SOURCES), name="source"),
    )

    student_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="enrolled")
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default="self")
    enrolled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class WaitlistEntry(BaseModel):
    """A place in a section's waitlist. Only ``active`` entries hold a position."""

    __tablename__ = "waitlist_entries"
    __table_args__ = (
        CheckConstraint(sql_in("status", WAITLIST_STATUSES), name="status"),
        CheckConstraint("position > 0", name="position_positive"),
        Index(None, "section_id", "status"),
        # One active entry per student and section, and one active entry per position.
        Index(
            "uq_waitlist_entries_active_student",
            "section_id",
            "student_user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_waitlist_entries_active_position",
            "section_id",
            "position",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    student_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")


class RegistrationHold(BaseModel):
    """A hold that blocks registration until released (for example a financial hold)."""

    __tablename__ = "registration_holds"
    __table_args__ = (
        # Hold types are data (for example academic, financial); only the format is fixed.
        CheckConstraint("type ~ '^[a-z][a-z_]*$'", name="type_format"),
        CheckConstraint("length(reason) > 0", name="reason_not_blank"),
        CheckConstraint(
            "released_at IS NULL OR released_at >= created_at", name="released_after_placed"
        ),
        Index(None, "student_user_id", "released_at"),
    )

    student_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    placed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
