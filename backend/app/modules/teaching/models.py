"""Teaching module tables: course materials and their search chunks, announcements,
assessments and quiz questions, submissions and their files, attendance.

Source: docs/database.md §3.6 and docs/tasks/phase-3-database-codex.md §5.6, §5.13.
Quizzes follow ADR-026 (question banks; multiple choice, multi-select, true/false, short answer
and numeric questions; server-side timing), which extends ADR-017.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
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
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.engine.default import DefaultExecutionContext
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in
from app.core.search import CHUNK_LANGUAGES, CONTENT_TSV_EXPRESSION, EMBEDDING_DIM

SCAN_STATUSES = ("scan_pending", "clean", "infected", "scan_failed")
MATERIAL_KINDS = ("file", "link", "text")
DRAFT_STATUSES = ("draft", "published")
ASSESSMENT_TYPES = ("assignment", "quiz", "exam")
RESULTS_RELEASE = ("immediate", "after_close", "manual")
# mcq: one option index; multi_select: a list of option indexes; true_false: a boolean;
# short_answer: a list of accepted answers (trimmed, case-insensitive);
# numeric: {"value", "tolerance"}.
QUESTION_TYPES = ("mcq", "true_false", "multi_select", "short_answer", "numeric")
OPTION_QUESTION_TYPES = ("mcq", "multi_select")
DIFFICULTIES = ("easy", "medium", "hard")
SUBMISSION_STATUSES = ("in_progress", "submitted", "graded")
ATTENDANCE_STATUSES = ("present", "absent", "late", "excused")


def _material_scan_status_default(context: DefaultExecutionContext) -> str | None:
    """Files start as ``scan_pending``; links and text have no scan status (task §5.6)."""
    return "scan_pending" if context.get_current_parameters().get("kind") == "file" else None


class CourseMaterial(BaseModel):
    __tablename__ = "course_materials"
    __table_args__ = (
        CheckConstraint(sql_in("kind", MATERIAL_KINDS), name="kind"),
        CheckConstraint(
            f"scan_status IS NULL OR {sql_in('scan_status', SCAN_STATUSES)}", name="scan_status"
        ),
        # Files must carry a scan status; links and text never do.
        CheckConstraint(
            "(kind = 'file') = (scan_status IS NOT NULL)", name="scan_status_only_for_files"
        ),
        CheckConstraint(
            "(kind <> 'file' OR storage_key IS NOT NULL) AND (kind <> 'link' OR url IS NOT NULL) "
            "AND (kind <> 'text' OR body IS NOT NULL)",
            name="content_matches_kind",
        ),
        CheckConstraint("length(title) > 0", name="title_not_blank"),
        CheckConstraint(
            f"language IS NULL OR {sql_in('language', CHUNK_LANGUAGES)}", name="language"
        ),
        CheckConstraint(
            "kind <> 'file' OR (filename IS NOT NULL AND content_type IS NOT NULL "
            "AND size_bytes IS NOT NULL AND sha256 IS NOT NULL)",
            name="file_details",
        ),
        CheckConstraint("size_bytes IS NULL OR size_bytes > 0", name="size_positive"),
        CheckConstraint("sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str | None] = mapped_column(Text)  # file: object storage key
    filename: Mapped[str | None] = mapped_column(Text)  # file: the uploaded file's name
    content_type: Mapped[str | None] = mapped_column(Text)  # file: from the type allowlist
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)  # link
    body: Mapped[str | None] = mapped_column(Text)  # text
    language: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Downloadable only when 'clean' (enforced by the API). The worker may update this column
    # and nothing else on this table (task §4.2).
    scan_status: Mapped[str | None] = mapped_column(Text, default=_material_scan_status_default)


class MaterialChunk(BaseModel):
    """A searchable piece of a material for assistant retrieval (pgvector and full text)."""

    __tablename__ = "material_chunks"
    __table_args__ = (
        UniqueConstraint("material_id", "chunk_index"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_not_negative"),
        CheckConstraint(sql_in("language", CHUNK_LANGUAGES), name="language"),
        Index(
            None,
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(None, "content_tsv", postgresql_using="gin"),
    )

    material_id: Mapped[UUID] = mapped_column(ForeignKey("course_materials.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # NULL until embeddings are computed; keyword search works without them (Q-12).
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    content_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(CONTENT_TSV_EXPRESSION, persisted=True)
    )


class Announcement(BaseModel):
    __tablename__ = "announcements"
    __table_args__ = (
        CheckConstraint(sql_in("status", DRAFT_STATUSES), name="status"),
        CheckConstraint("title_en IS NOT NULL OR title_ar IS NOT NULL", name="has_title"),
        CheckConstraint("body_en IS NOT NULL OR body_ar IS NOT NULL", name="has_body"),
        CheckConstraint(
            "(status = 'published') = (published_at IS NOT NULL)", name="published_at_matches"
        ),
    )

    # NULL means university-wide.
    section_id: Mapped[UUID | None] = mapped_column(ForeignKey("sections.id"), index=True)
    title_en: Mapped[str | None] = mapped_column(Text)
    title_ar: Mapped[str | None] = mapped_column(Text)
    body_en: Mapped[str | None] = mapped_column(Text)
    body_ar: Mapped[str | None] = mapped_column(Text)
    # Agents only draft (agent-design §6); publishing is a human action.
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Assessment(BaseModel):
    __tablename__ = "assessments"
    __table_args__ = (
        CheckConstraint(sql_in("type", ASSESSMENT_TYPES), name="type"),
        CheckConstraint(sql_in("status", DRAFT_STATUSES), name="status"),
        CheckConstraint(sql_in("results_release", RESULTS_RELEASE), name="results_release"),
        CheckConstraint(
            "opens_at IS NULL OR due_at IS NULL OR opens_at < due_at", name="opens_before_due"
        ),
        CheckConstraint("max_points > 0", name="max_points_positive"),
        CheckConstraint(
            "time_limit_minutes IS NULL OR time_limit_minutes > 0", name="time_limit_positive"
        ),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        CheckConstraint("draw_count IS NULL OR draw_count >= 1", name="draw_count_positive"),
        CheckConstraint("length(title) > 0", name="title_not_blank"),
        Index(None, "section_id", "due_at"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_points: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    time_limit_minutes: Mapped[int | None] = mapped_column(Integer)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    results_release: Mapped[str] = mapped_column(Text, nullable=False, server_default="after_close")
    shuffle: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    # Quizzes from a question bank: each attempt draws this many of the quiz's questions.
    draw_count: Mapped[int | None] = mapped_column(Integer)


class QuizQuestion(BaseModel):
    """A quiz question. ``correct_answer`` is never sent to students before release (T-I2);
    neither the worker nor ``app_readonly`` can select it."""

    __tablename__ = "quiz_questions"
    __table_args__ = (
        UniqueConstraint("assessment_id", "position"),
        CheckConstraint(sql_in("type", QUESTION_TYPES), name="type"),
        CheckConstraint("points > 0", name="points_positive"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("length(prompt) > 0", name="prompt_not_blank"),
        CheckConstraint(
            # CASE, not AND: NULL options must fail, and jsonb_array_length needs an array.
            "type NOT IN ('mcq', 'multi_select') OR CASE WHEN jsonb_typeof(options) = 'array' "
            "THEN jsonb_array_length(options) >= 2 ELSE false END",
            name="mcq_has_options",
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(ForeignKey("assessments.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[Any | None] = mapped_column(JSONB)
    correct_answer: Mapped[Any] = mapped_column(
        JSONB,
        nullable=False,
        comment="Never sent to students before results release (T-I2). Not readable by "
        "app_worker or app_readonly.",
    )
    points: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    bank_question_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("bank_questions.id"), index=True
    )


class QuestionBank(BaseModel):
    """Reusable questions for a course, shared by the instructors who teach it."""

    __tablename__ = "question_banks"
    __table_args__ = (CheckConstraint("length(title) > 0", name="title_not_blank"),)

    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id"), nullable=False, index=True)
    owner_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BankQuestion(BaseModel):
    __tablename__ = "bank_questions"
    __table_args__ = (
        CheckConstraint(sql_in("type", QUESTION_TYPES), name="type"),
        CheckConstraint(sql_in("difficulty", DIFFICULTIES), name="difficulty"),
        CheckConstraint("points > 0", name="points_positive"),
        CheckConstraint("length(prompt) > 0", name="prompt_not_blank"),
        CheckConstraint(
            "type NOT IN ('mcq', 'multi_select') OR CASE WHEN jsonb_typeof(options) = 'array' "
            "THEN jsonb_array_length(options) >= 2 ELSE false END",
            name="choice_has_options",
        ),
    )

    bank_id: Mapped[UUID] = mapped_column(
        ForeignKey("question_banks.id"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[Any | None] = mapped_column(JSONB)
    correct_answer: Mapped[Any] = mapped_column(
        JSONB, nullable=False, comment="Never sent to students (T-I2)."
    )
    points: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False, server_default="1")
    explanation: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(Text, nullable=False, server_default="medium")
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Submission(BaseModel):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("assessment_id", "enrollment_id", "attempt"),
        CheckConstraint(sql_in("status", SUBMISSION_STATUSES), name="status"),
        CheckConstraint("attempt >= 1", name="attempt_positive"),
        CheckConstraint(
            "deadline_at IS NULL OR deadline_at > started_at", name="deadline_after_start"
        ),
        CheckConstraint(
            "submitted_at IS NULL OR submitted_at >= started_at", name="submitted_after_start"
        ),
        CheckConstraint(
            "(status = 'in_progress') = (submitted_at IS NULL)", name="submitted_at_matches_status"
        ),
        CheckConstraint("auto_score IS NULL OR auto_score >= 0", name="auto_score_not_negative"),
        CheckConstraint(
            "manual_score IS NULL OR manual_score >= 0", name="manual_score_not_negative"
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(ForeignKey("assessments.id"), nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("enrollments.id"), nullable=False, index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set by the server from started_at and the time limit; the browser timer is display only.
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="in_progress")
    auto_score: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    answers: Mapped[Any | None] = mapped_column(JSONB)
    # The questions drawn for this attempt, in the order shown (bank-drawn or shuffled quizzes).
    question_ids: Mapped[Any | None] = mapped_column(JSONB)
    # Instructor grading: the final score for this attempt and written feedback.
    manual_score: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    feedback: Mapped[str | None] = mapped_column(Text)
    graded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SubmissionFile(BaseModel):
    __tablename__ = "submission_files"
    __table_args__ = (
        CheckConstraint(sql_in("scan_status", SCAN_STATUSES), name="scan_status"),
        CheckConstraint("size_bytes >= 0", name="size_not_negative"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("length(filename) > 0", name="filename_not_blank"),
    )

    submission_id: Mapped[UUID] = mapped_column(
        ForeignKey("submissions.id"), nullable=False, index=True
    )
    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    # Downloadable only when 'clean'. The worker may update this column only (task §4.2).
    scan_status: Mapped[str] = mapped_column(Text, nullable=False, server_default="scan_pending")


class AttendanceSession(BaseModel):
    __tablename__ = "attendance_sessions"
    __table_args__ = (
        UniqueConstraint(
            "section_id", "meeting_date", "section_meeting_id", postgresql_nulls_not_distinct=True
        ),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    meeting_date: Mapped[date] = mapped_column(Date, nullable=False)
    # NULL for an extra session outside the weekly schedule.
    section_meeting_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("section_meetings.id"), index=True
    )


class AttendanceRecord(BaseModel):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("attendance_session_id", "enrollment_id"),
        CheckConstraint(sql_in("status", ATTENDANCE_STATUSES), name="status"),
    )

    attendance_session_id: Mapped[UUID] = mapped_column(
        ForeignKey("attendance_sessions.id"), nullable=False
    )
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("enrollments.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
