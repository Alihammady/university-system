"""Scheduling module tables: sections, their instructors, rooms and weekly meetings.

Source: docs/database.md §3.4 and docs/tasks/phase-3-database-codex.md §5.4.
"""

from __future__ import annotations

from datetime import time
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in as _in

SECTION_STATUSES = ("planned", "open", "closed", "cancelled")
SECTION_INSTRUCTOR_ROLES = ("primary", "assistant")


class Room(BaseModel):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("length(code) > 0", name="code_not_blank"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    building: Mapped[str | None] = mapped_column(Text)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)


class Section(BaseModel):
    """A course offering in a semester. ``enrolled_count`` changes only under a row lock."""

    __tablename__ = "sections"
    __table_args__ = (
        UniqueConstraint("course_id", "semester_id", "section_code"),
        Index(None, "semester_id", "course_id"),
        CheckConstraint("length(section_code) > 0", name="section_code_not_blank"),
        CheckConstraint(_in("status", SECTION_STATUSES), name="status"),
        CheckConstraint("capacity >= 0", name="capacity_not_negative"),
        # docs/database.md §4 rule 4: the seat limit is also enforced by the database.
        CheckConstraint(
            "enrolled_count >= 0 AND enrolled_count <= capacity", name="enrolled_within_capacity"
        ),
        CheckConstraint("waitlist_capacity >= 0", name="waitlist_capacity_not_negative"),
        CheckConstraint(
            "attendance_warning_pct IS NULL OR (attendance_warning_pct > 0 "
            "AND attendance_warning_pct <= 100)",
            name="attendance_warning_pct_range",
        ),
        CheckConstraint("jsonb_typeof(late_policy) = 'object'", name="late_policy_is_object"),
    )

    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id"), nullable=False)
    semester_id: Mapped[UUID] = mapped_column(ForeignKey("semesters.id"), nullable=False)
    section_code: Mapped[str] = mapped_column(Text, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    enrolled_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    waitlist_capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Late submission rules, for example {"accept_until_hours": 48, "penalty_pct_per_day": 10}.
    late_policy: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # NULL uses the scale named by academic_settings gpa.default_grade_scale (Q-01).
    grade_scale_id: Mapped[UUID | None] = mapped_column(ForeignKey("grade_scales.id"), index=True)
    # Q-04: NULL falls back to academic_settings attendance.warning_pct.
    attendance_warning_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="planned")


class SectionInstructor(BaseModel):
    __tablename__ = "section_instructors"
    __table_args__ = (
        UniqueConstraint("section_id", "instructor_user_id"),
        CheckConstraint(_in("role", SECTION_INSTRUCTOR_ROLES), name="role"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    instructor_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default="primary")


class SectionMeeting(BaseModel):
    """A weekly meeting slot, in local (Asia/Beirut) time. Used for schedules and conflicts."""

    __tablename__ = "section_meetings"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 1 AND 7", name="weekday_range"),
        CheckConstraint("start_time < end_time", name="starts_before_ends"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False, index=True)
    # ISO weekday: 1 = Monday ... 7 = Sunday.
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    room_id: Mapped[UUID | None] = mapped_column(ForeignKey("rooms.id"), index=True)
