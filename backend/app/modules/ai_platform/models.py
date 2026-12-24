"""AI platform tables (docs/database.md §3.9, agent-design §11, task §5.11, §5.12, §7).

The Agent service has no database credentials (ADR-007): the Core API writes these rows on its
behalf. Proposals are confirm-before-write (ADR-008): an agent can only propose the eleven
operations in PROPOSAL_OPERATIONS, never publish, approve, grant roles or change AI settings.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import AuditColumns, BaseModel
from app.core.db.checks import sql_in
from app.modules.identity.models import AGENT_NAMES

# docs/agent-design.md §6; task §5.12. The CHECK rejects everything else, including
# grade.publish, grade.submit, approval decisions, role grants and AI settings changes.
PROPOSAL_OPERATIONS = (
    "enrollment.add",
    "enrollment.drop",
    "request.create",
    "grade.draft_scores",
    "assessment.create_draft",
    "announcement.create_draft",
    "request.decision",
    "risk_alert.update",
    "section.plan",
    "user.update",
    "bulk.operation",
)
PROPOSAL_STATUSES = ("pending", "confirmed", "rejected", "expired")
CONVERSATION_STATUSES = ("active", "ended")
MESSAGE_SENDERS = ("user", "agent")
ACTION_RESULTS = ("ok", "error", "denied", "timeout")
LOCALES = ("en", "ar")


class AgentConversation(BaseModel):
    __tablename__ = "agent_conversations"
    __table_args__ = (
        CheckConstraint(sql_in("locale", LOCALES), name="locale"),
        CheckConstraint(sql_in("status", CONVERSATION_STATUSES), name="status"),
        CheckConstraint("(status = 'ended') = (ended_at IS NOT NULL)", name="ended_at_matches"),
        Index(None, "user_id", "started_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    # The active role for the whole conversation (agent-design §3).
    role_context: Mapped[str] = mapped_column(ForeignKey("roles.code"), nullable=False, index=True)
    locale: Mapped[str] = mapped_column(Text, nullable=False, server_default="en")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(Text)
    # Q-09: academic_settings retention.ai_conversations_days after the last activity.
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentMessage(BaseModel):
    __tablename__ = "agent_messages"
    __table_args__ = (
        CheckConstraint(sql_in("sender", MESSAGE_SENDERS), name="sender"),
        CheckConstraint("jsonb_typeof(citations) = 'array'", name="citations_is_array"),
        Index(None, "conversation_id", "created_at"),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_conversations.id"), nullable=False
    )
    task_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), index=True)
    sender: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # True when the output filter blocked the reply (agent-design §9).
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())


class AIProposal(BaseModel):
    """A proposed write that the user must confirm (ADR-008). Expires after 30 minutes."""

    __tablename__ = "ai_proposals"
    __table_args__ = (
        CheckConstraint(sql_in("operation", PROPOSAL_OPERATIONS), name="operation"),
        CheckConstraint(sql_in("status", PROPOSAL_STATUSES), name="status"),
        CheckConstraint(sql_in("agent", AGENT_NAMES), name="agent"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_is_object"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint(
            "(status = 'confirmed') = (confirmed_at IS NOT NULL)", name="confirmed_at_matches"
        ),
        CheckConstraint(
            "(status IN ('confirmed', 'rejected')) = (decided_at IS NOT NULL)",
            name="decided_at_matches",
        ),
        # One pending proposal per target per task (agent-design §6).
        Index(
            "uq_ai_proposals_pending_target",
            "task_id",
            "target_type",
            "target_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            postgresql_nulls_not_distinct=True,
        ),
        Index(None, "user_id", "status"),
        Index(
            "ix_ai_proposals_pending_expires_at",
            "expires_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    operation: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    preview: Mapped[Any | None] = mapped_column(JSONB)  # dry-run diff computed by the Core API
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_conversations.id"), index=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now() + interval '30 minutes'"),
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_ref: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)


class AgentAction(BaseModel):
    """One row per tool call (agent-design §7), with redacted input."""

    __tablename__ = "agent_actions"
    __table_args__ = (
        CheckConstraint(sql_in("agent", AGENT_NAMES), name="agent"),
        CheckConstraint(sql_in("result_status", ACTION_RESULTS), name="result_status"),
        CheckConstraint("tool ~ '^[a-z][a-z0-9_]*$'", name="tool_format"),
        CheckConstraint("retry_count >= 0", name="retry_count_not_negative"),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_not_negative"),
        Index(None, "user_id", "created_at"),
    )

    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_conversations.id"), index=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    active_role: Mapped[str] = mapped_column(Text, nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    tool: Mapped[str] = mapped_column(Text, nullable=False)
    input: Mapped[Any | None] = mapped_column(JSONB)  # redacted before storage
    result_status: Mapped[str] = mapped_column(Text, nullable=False)
    error_code: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    proposal_id: Mapped[UUID | None] = mapped_column(ForeignKey("ai_proposals.id"), index=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    trace_id: Mapped[str | None] = mapped_column(Text)


class LLMUsage(BaseModel):
    """Metering (ADR-009, NFR-12). Written by the Core API only; prices live in ai_settings."""

    __tablename__ = "llm_usage"
    __table_args__ = (
        CheckConstraint(sql_in("agent", AGENT_NAMES), name="agent"),
        CheckConstraint("provider ~ '^[a-z][a-z0-9_-]*$'", name="provider_format"),
        CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0 AND cached_tokens >= 0",
            name="tokens_not_negative",
        ),
        CheckConstraint("est_cost_usd >= 0", name="cost_not_negative"),
        Index(None, "occurred_at"),
        Index(None, "agent", "occurred_at"),
        Index(None, "user_id", "occurred_at"),
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    feature: Mapped[str] = mapped_column(Text, nullable=False)  # for example chat, classification
    provider: Mapped[str] = mapped_column(Text, nullable=False)  # includes mock
    model: Mapped[str] = mapped_column(Text, nullable=False)
    effort: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cached_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    est_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, server_default="0"
    )
    task_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    conversation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agent_conversations.id"), index=True
    )


class AISetting(AuditColumns):
    """Switches, model profiles, limits and prices (FR-D-11). Changing limits needs approval."""

    __tablename__ = "ai_settings"
    __table_args__ = (CheckConstraint("key ~ '^ai(\\.[a-z][a-z0-9_]*)+$'", name="key_format"),)

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
