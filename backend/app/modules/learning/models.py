"""Learning content (ADR-025): modules group ordered items; students' progress is per enrollment.

Items are pages (text), links, videos (a URL), course materials or assessments. Progress rows
belong to an enrollment, so the same row-level security as attendance and submissions applies.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel
from app.core.db.checks import sql_in

MODULE_STATUSES = ("draft", "published")
ITEM_KINDS = ("page", "link", "video", "material", "assessment")


class CourseModule(BaseModel):
    __tablename__ = "course_modules"
    __table_args__ = (
        CheckConstraint(sql_in("status", MODULE_STATUSES), name="status"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("length(title) > 0", name="title_not_blank"),
        Index(None, "section_id", "position"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    unlock_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModuleItem(BaseModel):
    __tablename__ = "module_items"
    __table_args__ = (
        CheckConstraint(sql_in("kind", ITEM_KINDS), name="kind"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("length(title) > 0", name="title_not_blank"),
        CheckConstraint("kind NOT IN ('link', 'video') OR url IS NOT NULL", name="url_required"),
        CheckConstraint("kind <> 'page' OR body IS NOT NULL", name="body_required"),
        CheckConstraint("kind <> 'material' OR material_id IS NOT NULL", name="material_required"),
        CheckConstraint(
            "kind <> 'assessment' OR assessment_id IS NOT NULL", name="assessment_required"
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes > 0", name="minutes_positive"
        ),
        Index(None, "module_id", "position"),
    )

    module_id: Mapped[UUID] = mapped_column(ForeignKey("course_modules.id"), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    material_id: Mapped[UUID | None] = mapped_column(ForeignKey("course_materials.id"), index=True)
    assessment_id: Mapped[UUID | None] = mapped_column(ForeignKey("assessments.id"), index=True)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())
    estimated_minutes: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ItemProgress(BaseModel):
    __tablename__ = "item_progress"
    __table_args__ = (UniqueConstraint("item_id", "enrollment_id"),)

    item_id: Mapped[UUID] = mapped_column(ForeignKey("module_items.id"), nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(
        ForeignKey("enrollments.id"), nullable=False, index=True
    )
    first_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
