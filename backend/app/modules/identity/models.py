"""Identity module tables: accounts, roles, credentials, agent delegations and people profiles.

Source: docs/database.md §3.1-§3.2 and docs/tasks/phase-3-database-codex.md §5.1-§5.2, §5.11.
Profile columns that reference academic tables (``program_id``, ``admit_semester_id``,
``department_id``) got their foreign keys in the academics migration (Phase 3 PR 3), because
those tables did not exist when the identity migration ran.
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
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, INET
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import AuditColumns, BaseModel
from app.core.db.checks import sql_in as _in

AGENT_NAMES = (
    "manager",
    "student_agent",
    "instructor_agent",
    "administration_agent",
    "data_ml_agent",
)


class User(BaseModel):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("status", ("active", "locked", "deactivated")), name="status"),
        CheckConstraint(_in("preferred_locale", ("en", "ar")), name="preferred_locale"),
        CheckConstraint("length(full_name_en) > 0", name="full_name_en_not_blank"),
    )

    email: Mapped[str] = mapped_column(CITEXT, nullable=False, unique=True)
    # Argon2id hash computed by the application; NULL for SSO-only accounts (ADR-003).
    password_hash: Mapped[str | None] = mapped_column(Text)
    full_name_en: Mapped[str] = mapped_column(Text, nullable=False)
    full_name_ar: Mapped[str | None] = mapped_column(Text)
    preferred_locale: Mapped[str] = mapped_column(Text, nullable=False, server_default="en")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserIdentity(BaseModel):
    """External OIDC identity linked to a user (SSO-ready, ADR-003)."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject"),
        CheckConstraint("length(provider) > 0 AND length(subject) > 0", name="not_blank"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(CITEXT)


class Role(BaseModel):
    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint("code ~ '^[a-z][a-z_]*$'", name="code_format"),
        # ADR-019: the Advisor role was removed and must not come back as data.
        CheckConstraint("code <> 'advisor'", name="no_advisor"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_en: Mapped[str] = mapped_column(Text, nullable=False)
    name_ar: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())


class Permission(BaseModel):
    __tablename__ = "permissions"
    __table_args__ = (
        CheckConstraint("code ~ '^[a-z][a-z_]*:[a-z][a-z_]*(:[a-z][a-z_]*)?$'", name="code_format"),
        CheckConstraint(_in("kind", ("user", "service")), name="kind"),
    )

    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    # "service" scopes belong to service credentials (ML service, worker) and can never be
    # granted to a role; a trigger on role_permissions enforces this.
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default="user")
    description_en: Mapped[str | None] = mapped_column(Text)


class RolePermission(BaseModel):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)

    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id"), nullable=False)
    permission_id: Mapped[UUID] = mapped_column(
        ForeignKey("permissions.id"), nullable=False, index=True
    )


class UserRole(BaseModel):
    """A role grant, optionally scoped to a department or a section."""

    __tablename__ = "user_roles"
    __table_args__ = (
        CheckConstraint(_in("scope_type", ("global", "department", "section")), name="scope_type"),
        CheckConstraint(
            "(scope_type = 'global') = (scope_id IS NULL)", name="scope_id_matches_scope_type"
        ),
        UniqueConstraint(
            "user_id", "role_id", "scope_type", "scope_id", postgresql_nulls_not_distinct=True
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id"), nullable=False, index=True)
    scope_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="global")
    scope_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    granted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshToken(BaseModel):
    """Rotating refresh tokens with reuse detection; only a hash is stored."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index(None, "user_id", "expires_at"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    family_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[UUID | None] = mapped_column(ForeignKey("refresh_tokens.id"), index=True)


class PasswordResetToken(BaseModel):
    """Single-use, time-limited password reset tokens (security.md §2); only a hash is stored.

    Issued by an administrator or registrar for an account they manage. ``created_by`` is the
    staff member who initiated the reset.
    """

    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        Index(None, "user_id", "expires_at"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MfaFactor(BaseModel):
    __tablename__ = "mfa_factors"
    __table_args__ = (CheckConstraint(_in("type", ("totp",)), name="type"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(Text, nullable=False, server_default="totp")
    # Encrypted by the application; no plaintext secret is ever stored.
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginAttempt(BaseModel):
    """Login attempts for rate limiting and lockout (docs/security.md §2)."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index(None, "email", "attempted_at"),
        Index(None, "ip", "attempted_at"),
    )

    email: Mapped[str] = mapped_column(CITEXT, nullable=False)
    ip: Mapped[str | None] = mapped_column(INET)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AgentDelegation(BaseModel):
    """What an agent task was allowed to do on a user's behalf (ADR-007, agent-design §11).

    Lets an AI administrator revoke a delegation mid-session and audits each task's scopes.
    """

    __tablename__ = "agent_delegations"
    __table_args__ = (
        CheckConstraint(_in("agent", AGENT_NAMES), name="agent"),
        CheckConstraint("expires_at > issued_at", name="expires_after_issue"),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= issued_at", name="revoked_after_issue"
        ),
        Index(None, "user_id", "issued_at"),
    )

    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, unique=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    active_role: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StudentProfile(AuditColumns):
    __tablename__ = "student_profiles"
    __table_args__ = (
        CheckConstraint(
            _in("standing", ("good", "probation", "suspended", "graduated")), name="standing"
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    student_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    program_id: Mapped[UUID | None] = mapped_column(ForeignKey("programs.id"), index=True)
    admit_semester_id: Mapped[UUID | None] = mapped_column(ForeignKey("semesters.id"), index=True)
    standing: Mapped[str] = mapped_column(Text, nullable=False, server_default="good")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstructorProfile(AuditColumns):
    __tablename__ = "instructor_profiles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    employee_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    department_id: Mapped[UUID | None] = mapped_column(ForeignKey("departments.id"), index=True)
    title: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StaffProfile(AuditColumns):
    """Administration and registrar staff."""

    __tablename__ = "staff_profiles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    employee_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    department_id: Mapped[UUID | None] = mapped_column(ForeignKey("departments.id"), index=True)
    position: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
