"""Discussion forums per course offering, and private message threads (ADR-025)."""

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
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import BaseModel


class ForumTopic(BaseModel):
    __tablename__ = "forum_topics"
    __table_args__ = (
        CheckConstraint("length(title) > 0", name="title_not_blank"),
        CheckConstraint("length(body) > 0", name="body_not_blank"),
        CheckConstraint("post_count >= 0", name="post_count_not_negative"),
        Index(None, "section_id", "last_post_at"),
    )

    section_id: Mapped[UUID] = mapped_column(ForeignKey("sections.id"), nullable=False)
    author_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    post_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_post_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ForumPost(BaseModel):
    __tablename__ = "forum_posts"
    __table_args__ = (
        CheckConstraint("length(body) > 0", name="body_not_blank"),
        Index(None, "topic_id", "created_at"),
    )

    topic_id: Mapped[UUID] = mapped_column(ForeignKey("forum_topics.id"), nullable=False)
    author_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    parent_post_id: Mapped[UUID | None] = mapped_column(ForeignKey("forum_posts.id"), index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MessageThread(BaseModel):
    __tablename__ = "message_threads"
    __table_args__ = (CheckConstraint("length(subject) > 0", name="subject_not_blank"),)

    section_id: Mapped[UUID | None] = mapped_column(ForeignKey("sections.id"), index=True)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ThreadParticipant(BaseModel):
    __tablename__ = "thread_participants"
    __table_args__ = (UniqueConstraint("thread_id", "user_id"),)

    thread_id: Mapped[UUID] = mapped_column(ForeignKey("message_threads.id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(BaseModel):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("length(body) > 0", name="body_not_blank"),
        Index(None, "thread_id", "created_at"),
    )

    thread_id: Mapped[UUID] = mapped_column(ForeignKey("message_threads.id"), nullable=False)
    author_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
