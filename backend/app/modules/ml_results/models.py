"""ML results tables (docs/database.md §3.9, task §5.14).

The ML service has no database credentials (ADR-007): it writes through the Core API with the
``ml_results:write`` service scope. Predictions are advisory only; students never see risk
(Q-07). Every output names its model, whose ``data_source`` says synthetic or real.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

MODEL_KINDS = ("risk", "recommendation")
DATA_SOURCES = ("synthetic", "real")
MODEL_STATUSES = ("candidate", "production", "retired")
RISK_LEVELS = ("low", "medium", "high")
ALERT_STATUSES = ("open", "acknowledged", "closed")


class MLModel(BaseModel):
    __tablename__ = "ml_models"
    __table_args__ = (
        UniqueConstraint("name", "version"),
        CheckConstraint(sql_in("kind", MODEL_KINDS), name="kind"),
        CheckConstraint(sql_in("data_source", DATA_SOURCES), name="data_source"),
        CheckConstraint(sql_in("status", MODEL_STATUSES), name="status"),
        CheckConstraint("jsonb_typeof(metrics) = 'object'", name="metrics_is_object"),
        # At most one production version per model name.
        Index(
            "uq_ml_models_production_name",
            "name",
            unique=True,
            postgresql_where=text("status = 'production'"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    data_source: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="candidate")
    model_card_uri: Mapped[str | None] = mapped_column(Text)


class RiskPrediction(BaseModel):
    """An advisory risk score for a student, optionally for one section."""

    __tablename__ = "risk_predictions"
    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 1", name="risk_score_range"),
        CheckConstraint(sql_in("risk_level", RISK_LEVELS), name="risk_level"),
        CheckConstraint("jsonb_typeof(top_factors) = 'array'", name="top_factors_is_array"),
        Index(
            "ix_risk_predictions_student_user_id_computed_at",
            "student_user_id",
            text("computed_at DESC"),
        ),
    )

    student_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    section_id: Mapped[UUID | None] = mapped_column(ForeignKey("sections.id"), index=True)
    model_id: Mapped[UUID] = mapped_column(ForeignKey("ml_models.id"), nullable=False, index=True)
    risk_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    risk_level: Mapped[str] = mapped_column(Text, nullable=False)
    top_factors: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class RiskAlert(BaseModel):
    """The Registrar's alert queue (FR-R-01): raised when a nightly score rises to high."""

    __tablename__ = "risk_alerts"
    __table_args__ = (
        CheckConstraint(sql_in("status", ALERT_STATUSES), name="status"),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closed_at_matches"),
        Index(None, "status", "assigned_to"),
    )

    risk_prediction_id: Mapped[UUID] = mapped_column(
        ForeignKey("risk_predictions.id"), nullable=False, index=True
    )
    student_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    assigned_to: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    action_note: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CourseRecommendation(BaseModel):
    """A recommended course. Only courses the student is eligible for are stored."""

    __tablename__ = "course_recommendations"
    __table_args__ = (
        UniqueConstraint("student_user_id", "semester_id", "course_id", "model_id"),
        CheckConstraint("score >= 0 AND score <= 1", name="score_range"),
        CheckConstraint("jsonb_typeof(reasons) = 'array'", name="reasons_is_array"),
    )

    student_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    semester_id: Mapped[UUID] = mapped_column(
        ForeignKey("semesters.id"), nullable=False, index=True
    )
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id"), nullable=False, index=True)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    reasons: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    model_id: Mapped[UUID] = mapped_column(ForeignKey("ml_models.id"), nullable=False, index=True)
