"""Academics module tables: departments, programs, the course catalog, semesters and the
configurable academic rules (grade scales and ``academic_settings``).

Source: docs/database.md §3.3 and docs/tasks/phase-3-database-codex.md §2.3, §5.3.
Q-01 and Q-04 defaults are data in these tables, never hard-coded logic (task §2.3).
Policy documents and their search chunks (task §5.13) were added in Phase 3 PR 7.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import AuditColumns, BaseModel
from app.core.db.checks import sql_in as _in
from app.core.search import CHUNK_LANGUAGES, CONTENT_TSV_EXPRESSION, EMBEDDING_DIM

SEMESTER_TERMS = ("FA", "SP", "SU")
SEMESTER_STATUSES = ("planned", "active", "closed")
DEGREE_LEVELS = ("diploma", "bachelor", "master", "doctorate")
CALENDAR_EVENT_TYPES = (
    "classes_start",
    "add_drop_end",
    "withdraw_deadline",
    "classes_end",
    "exams_start",
    "exams_end",
    "grades_due",
    "holiday",
)


class Department(BaseModel):
    __tablename__ = "departments"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z][A-Z0-9]*$'", name="code_format"),
        CheckConstraint("length(name_en) > 0", name="name_en_not_blank"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_en: Mapped[str] = mapped_column(Text, nullable=False)
    name_ar: Mapped[str | None] = mapped_column(Text)
    # Display only. Authority comes from a department-scoped dept_head role grant (user_roles).
    head_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Program(BaseModel):
    __tablename__ = "programs"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z][A-Z0-9_-]*$'", name="code_format"),
        CheckConstraint(_in("degree_level", DEGREE_LEVELS), name="degree_level"),
        CheckConstraint("total_credits > 0", name="total_credits_positive"),
        CheckConstraint(
            "min_credits_per_term IS NULL OR min_credits_per_term >= 0",
            name="min_credits_not_negative",
        ),
        CheckConstraint(
            "max_credits_per_term IS NULL OR max_credits_per_term > 0",
            name="max_credits_positive",
        ),
        CheckConstraint(
            "min_credits_per_term IS NULL OR max_credits_per_term IS NULL "
            "OR min_credits_per_term <= max_credits_per_term",
            name="credit_limits_ordered",
        ),
    )

    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_en: Mapped[str] = mapped_column(Text, nullable=False)
    name_ar: Mapped[str | None] = mapped_column(Text)
    degree_level: Mapped[str] = mapped_column(Text, nullable=False)
    total_credits: Mapped[int] = mapped_column(Integer, nullable=False)
    # Q-04: NULL falls back to academic_settings registration.{min,max}_credits_per_term.
    min_credits_per_term: Mapped[int | None] = mapped_column(Integer)
    max_credits_per_term: Mapped[int | None] = mapped_column(Integer)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Course(BaseModel):
    """A catalog entry. Sections are its offerings in a semester."""

    __tablename__ = "courses"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z][A-Z0-9-]*$'", name="code_format"),
        CheckConstraint("length(title_en) > 0", name="title_en_not_blank"),
        CheckConstraint("credits >= 0", name="credits_not_negative"),
    )

    department_id: Mapped[UUID] = mapped_column(
        ForeignKey("departments.id"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    title_en: Mapped[str] = mapped_column(Text, nullable=False)
    title_ar: Mapped[str | None] = mapped_column(Text)
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    # Q-01: only courses with counts_in_gpa contribute to the GPA.
    counts_in_gpa: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CoursePrerequisite(BaseModel):
    __tablename__ = "course_prerequisites"
    __table_args__ = (
        CheckConstraint("course_id <> prerequisite_course_id", name="not_self"),
        UniqueConstraint("course_id", "prerequisite_course_id"),
    )

    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id"), nullable=False)
    prerequisite_course_id: Mapped[UUID] = mapped_column(
        ForeignKey("courses.id"), nullable=False, index=True
    )
    # Letter from the section's grade scale; NULL means any passing grade.
    min_grade: Mapped[str | None] = mapped_column(Text)


class Semester(BaseModel):
    __tablename__ = "semesters"
    __table_args__ = (
        CheckConstraint(r"code ~ '^\d{4}-(FA|SP|SU)$'", name="code_format"),
        CheckConstraint(_in("term", SEMESTER_TERMS), name="term"),
        CheckConstraint("right(code, 2) = term", name="code_matches_term"),
        CheckConstraint(_in("status", SEMESTER_STATUSES), name="status"),
        CheckConstraint("starts_on < ends_on", name="starts_before_ends"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    term: Mapped[str] = mapped_column(Text, nullable=False)
    name_en: Mapped[str] = mapped_column(Text, nullable=False)
    name_ar: Mapped[str | None] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="planned")


class AcademicCalendarEvent(BaseModel):
    __tablename__ = "academic_calendar_events"
    __table_args__ = (
        CheckConstraint(_in("type", CALENDAR_EVENT_TYPES), name="type"),
        UniqueConstraint("semester_id", "type", "event_date"),
    )

    semester_id: Mapped[UUID] = mapped_column(ForeignKey("semesters.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    name_en: Mapped[str | None] = mapped_column(Text)
    name_ar: Mapped[str | None] = mapped_column(Text)


class RegistrationWindow(BaseModel):
    __tablename__ = "registration_windows"
    __table_args__ = (
        CheckConstraint("opens_at < closes_at", name="opens_before_closes"),
        CheckConstraint("jsonb_typeof(audience) = 'object'", name="audience_is_object"),
    )

    semester_id: Mapped[UUID] = mapped_column(
        ForeignKey("semesters.id"), nullable=False, index=True
    )
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Filter rules, for example {"programs": ["BSC-CS"], "min_credits_earned": 30}.
    # An empty object means every student.
    audience: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class GradeScale(BaseModel):
    """A configurable letter-grade scale (Q-01). ``default_4_0`` is seeded as a placeholder."""

    __tablename__ = "grade_scales"
    __table_args__ = (CheckConstraint("name ~ '^[a-z][a-z0-9_]*$'", name="name_format"),)

    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    description_en: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)


class GradeScaleEntry(BaseModel):
    """One letter of a scale. Letters outside the GPA (W, I, P) have no score or points."""

    __tablename__ = "grade_scale_entries"
    __table_args__ = (
        UniqueConstraint("grade_scale_id", "letter"),
        CheckConstraint("letter ~ '^[A-Z][A-Z+-]?$'", name="letter_format"),
        CheckConstraint("min_score IS NULL OR min_score BETWEEN 0 AND 100", name="min_score_range"),
        CheckConstraint(
            "grade_points IS NULL OR grade_points >= 0", name="grade_points_not_negative"
        ),
        CheckConstraint(
            "NOT counts_in_gpa OR (min_score IS NOT NULL AND grade_points IS NOT NULL)",
            name="gpa_entry_has_score_and_points",
        ),
    )

    grade_scale_id: Mapped[UUID] = mapped_column(ForeignKey("grade_scales.id"), nullable=False)
    letter: Mapped[str] = mapped_column(Text, nullable=False)
    min_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    grade_points: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    counts_in_gpa: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())


class AcademicSetting(AuditColumns):
    """University-wide defaults for Q-01, Q-04 and Q-09 (task §2.3), keyed by a dotted name."""

    __tablename__ = "academic_settings"
    __table_args__ = (
        CheckConstraint("key ~ '^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$'", name="key_format"),
    )

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class PolicyDocument(BaseModel):
    """A university policy for assistant search (task §5.13). Owned by academics."""

    __tablename__ = "policy_documents"
    __table_args__ = (
        UniqueConstraint("title_en", "version"),
        CheckConstraint(_in("status", ("draft", "published", "retired")), name="status"),
        CheckConstraint("length(title_en) > 0", name="title_en_not_blank"),
    )

    title_en: Mapped[str] = mapped_column(Text, nullable=False)
    title_ar: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text, nullable=False, server_default="1")
    effective_from: Mapped[date | None] = mapped_column(Date)
    storage_key: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")


class PolicyChunk(BaseModel):
    """A searchable piece of a policy (pgvector and full text, Q-12)."""

    __tablename__ = "policy_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_not_negative"),
        CheckConstraint(_in("language", CHUNK_LANGUAGES), name="language"),
        Index(
            None,
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(None, "content_tsv", postgresql_using="gin"),
    )

    document_id: Mapped[UUID] = mapped_column(ForeignKey("policy_documents.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    content_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(CONTENT_TSV_EXPRESSION, persisted=True)
    )
