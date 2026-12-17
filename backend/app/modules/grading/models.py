"""Grading module tables (docs/database.md §3.7, task §5.7).

Final grades are versioned: a published row is never edited. An approved amendment supersedes it
and a new row carries the corrected grade (trigger ``app.protect_published_final_grade``). GPA is
computed from published rows, never stored as a source of truth. ``transcript_snapshots`` is
later (FR-S-13).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

SCORE_STATUSES = ("draft", "released")
FINAL_GRADE_STATUSES = ("draft", "submitted", "approved", "published", "superseded")
GRADE_CHANGE_STATUSES = ("pending", "approved", "rejected", "applied")


class GradeItem(BaseModel):
    """A weighted part of a section's grade. Weights per section total 100 (service check)."""

    __tablename__ = "grade_items"
    __table_args__ = (
        UniqueConstraint("section_id", "name"),
        CheckConstraint("weight > 0 AND weight <= 100", name="weight_range"),
        CheckConstraint("length(name) > 0", name="name_not_blank"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    assessment_id: Mapped[UUID | None] = mapped_column(ForeignKey("assessments.id"), unique=True)


class Score(BaseModel):
    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint("grade_item_id", "enrollment_id"),
        CheckConstraint(sql_in("status", SCORE_STATUSES), name="status"),
        CheckConstraint("score >= 0", name="score_not_negative"),
        CheckConstraint(
            "(status = 'released') = (released_at IS NOT NULL)", name="released_at_matches"
        ),
    )

    grade_item_id: Mapped[UUID] = mapped_column(ForeignKey("grade_items.id"), nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("enrollments.id"), nullable=False, index=True
    )
    score: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FinalGrade(BaseModel):
    __tablename__ = "final_grades"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "version"),
        # Only one current (non-superseded) version per enrollment (database.md §5).
        Index(
            "uq_final_grades_current_enrollment",
            "enrollment_id",
            unique=True,
            postgresql_where=text("status <> 'superseded'"),
        ),
        CheckConstraint(sql_in("status", FINAL_GRADE_STATUSES), name="status"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "numeric_score IS NULL OR numeric_score BETWEEN 0 AND 100", name="numeric_score_range"
        ),
        CheckConstraint(
            "grade_points IS NULL OR grade_points >= 0", name="grade_points_not_negative"
        ),
        CheckConstraint(
            "status = 'draft' OR letter IS NOT NULL", name="letter_required_after_draft"
        ),
        CheckConstraint(
            "(status IN ('published', 'superseded')) = (published_at IS NOT NULL)",
            name="published_at_matches_status",
        ),
    )

    enrollment_id: Mapped[UUID] = mapped_column(ForeignKey("enrollments.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    numeric_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    letter: Mapped[str | None] = mapped_column(Text)
    grade_points: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    # The amendment that created this version (NULL for version 1).
    amendment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("grade_change_requests.id", use_alter=True), index=True
    )


class GradeChangeRequest(BaseModel):
    """An amendment to a published grade. Approval (approvals table, operation ``grade.amend``)
    lets the approvals service supersede the old version and insert a new one."""

    __tablename__ = "grade_change_requests"
    __table_args__ = (
        CheckConstraint(sql_in("status", GRADE_CHANGE_STATUSES), name="status"),
        CheckConstraint("length(reason) > 0", name="reason_required"),
        CheckConstraint(
            "proposed_score IS NULL OR proposed_score BETWEEN 0 AND 100",
            name="proposed_score_range",
        ),
        CheckConstraint(
            "proposed_score IS NOT NULL OR proposed_letter IS NOT NULL", name="proposes_a_change"
        ),
    )

    final_grade_id: Mapped[UUID] = mapped_column(
        ForeignKey("final_grades.id"), nullable=False, index=True
    )
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    proposed_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    proposed_letter: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
