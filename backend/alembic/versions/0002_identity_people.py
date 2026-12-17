"""Identity and people tables, grants and triggers (Phase 3 PR 2).

Tables: docs/tasks/phase-3-database-codex.md §5.1, §5.2, §5.11 (agent_delegations).
Grants follow ADR-024 and the worker matrix in task §4.2. Reference data (roles, permissions)
is loaded by the seed command (`make seed`), not by this migration.

Revision ID: 0002_identity_people
Revises: 0001_database_foundation
Create Date: 2026-12-17 19:34:56.507673
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.db.ddl import grant_if_role_exists
from app.core.db.triggers import create_updated_at_trigger, drop_updated_at_trigger

revision = "0002_identity_people"
down_revision = "0001_database_foundation"
branch_labels = None
depends_on = None

TABLES = (
    "users",
    "user_identities",
    "roles",
    "permissions",
    "role_permissions",
    "user_roles",
    "refresh_tokens",
    "mfa_factors",
    "login_attempts",
    "agent_delegations",
    "student_profiles",
    "instructor_profiles",
    "staff_profiles",
)
# app_api may delete only link and credential rows; people and catalogue rows are soft-deleted or
# permanent (docs/database.md §1).
API_DELETABLE = (
    "user_identities",
    "role_permissions",
    "user_roles",
    "refresh_tokens",
    "mfa_factors",
    "login_attempts",
)
# app_readonly never sees credentials, password hashes or agent delegations.
READONLY_TABLES = (
    "roles",
    "permissions",
    "role_permissions",
    "user_roles",
    "student_profiles",
    "instructor_profiles",
    "staff_profiles",
)
USERS_PUBLIC_COLUMNS = (
    "id, email, full_name_en, full_name_ar, preferred_locale, status, last_login_at, "
    "deleted_at, created_at, updated_at, created_by, updated_by"
)


def _grants_and_triggers() -> None:
    for table in TABLES:
        op.execute(create_updated_at_trigger(table))
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON {', '.join(TABLES)} TO app_api")
    op.execute(f"GRANT DELETE ON {', '.join(API_DELETABLE)} TO app_api")
    # Worker matrix (task §4.2): notification recipients only. No password_hash, no credentials.
    op.execute("GRANT SELECT (id, email, preferred_locale, status) ON users TO app_worker")
    op.execute("GRANT SELECT ON roles, user_roles TO app_worker")
    op.execute(grant_if_role_exists(f"SELECT ON {', '.join(READONLY_TABLES)}", "app_readonly"))
    op.execute(grant_if_role_exists(f"SELECT ({USERS_PUBLIC_COLUMNS}) ON users", "app_readonly"))

    # Service scopes (kind = 'service') belong to service credentials and can never be granted
    # to a user role (ADR-007, ADR-024).
    op.execute(
        """
        CREATE FUNCTION app.reject_service_permission_grant()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM public.permissions p
                WHERE p.id = NEW.permission_id AND p.kind = 'service'
            ) THEN
                RAISE EXCEPTION 'service scope % cannot be granted to a role',
                    (SELECT code FROM public.permissions WHERE id = NEW.permission_id)
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_role_permissions_reject_service_scope "
        "BEFORE INSERT OR UPDATE ON role_permissions "
        "FOR EACH ROW EXECUTE FUNCTION app.reject_service_permission_grant()"
    )
    # Changing a permission to kind 'service' while roles hold it would bypass the check.
    op.execute(
        """
        CREATE FUNCTION app.reject_granted_permission_kind_change()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            IF NEW.kind = 'service' AND OLD.kind <> 'service' AND EXISTS (
                SELECT 1 FROM public.role_permissions rp WHERE rp.permission_id = NEW.id
            ) THEN
                RAISE EXCEPTION 'permission % is granted to a role and cannot become a service scope',
                    NEW.code USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_permissions_reject_kind_change "
        "BEFORE UPDATE OF kind ON permissions "
        "FOR EACH ROW EXECUTE FUNCTION app.reject_granted_permission_kind_change()"
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("full_name_en", sa.Text(), nullable=False),
        sa.Column("full_name_ar", sa.Text(), nullable=True),
        sa.Column("preferred_locale", sa.Text(), server_default="en", nullable=False),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "preferred_locale IN ('en', 'ar')", name=op.f("ck_users_preferred_locale")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'locked', 'deactivated')", name=op.f("ck_users_status")
        ),
        sa.CheckConstraint(
            "length(full_name_en) > 0", name=op.f("ck_users_full_name_en_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_users_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_users_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "agent_delegations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("agent", sa.Text(), nullable=False),
        sa.Column("active_role", sa.Text(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "agent IN ('manager', 'student_agent', 'instructor_agent', 'administration_agent', 'data_ml_agent')",
            name=op.f("ck_agent_delegations_agent"),
        ),
        sa.CheckConstraint(
            "expires_at > issued_at", name=op.f("ck_agent_delegations_expires_after_issue")
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= issued_at",
            name=op.f("ck_agent_delegations_revoked_after_issue"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_agent_delegations_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_agent_delegations_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_agent_delegations_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_delegations")),
        sa.UniqueConstraint("task_id", name=op.f("uq_agent_delegations_task_id")),
    )
    op.create_index(
        op.f("ix_agent_delegations_user_id_issued_at"),
        "agent_delegations",
        ["user_id", "issued_at"],
        unique=False,
    )
    op.create_table(
        "instructor_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("employee_number", sa.Text(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_instructor_profiles_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_instructor_profiles_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_instructor_profiles_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_instructor_profiles")),
        sa.UniqueConstraint("employee_number", name=op.f("uq_instructor_profiles_employee_number")),
    )
    op.create_index(
        op.f("ix_instructor_profiles_department_id"),
        "instructor_profiles",
        ["department_id"],
        unique=False,
    )
    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column(
            "attempted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_login_attempts_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_login_attempts_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_login_attempts")),
    )
    op.create_index(
        op.f("ix_login_attempts_email_attempted_at"),
        "login_attempts",
        ["email", "attempted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_login_attempts_ip_attempted_at"),
        "login_attempts",
        ["ip", "attempted_at"],
        unique=False,
    )
    op.create_table(
        "mfa_factors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), server_default="totp", nullable=False),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("type IN ('totp')", name=op.f("ck_mfa_factors_type")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_mfa_factors_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_mfa_factors_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_mfa_factors_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mfa_factors")),
    )
    op.create_index(op.f("ix_mfa_factors_user_id"), "mfa_factors", ["user_id"], unique=False)
    op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="user", nullable=False),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "code ~ '^[a-z][a-z_]*:[a-z][a-z_]*(:[a-z][a-z_]*)?$'",
            name=op.f("ck_permissions_code_format"),
        ),
        sa.CheckConstraint("kind IN ('user', 'service')", name=op.f("ck_permissions_kind")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_permissions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_permissions_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_refresh_tokens_expires_after_creation")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_refresh_tokens_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by"],
            ["refresh_tokens.id"],
            name=op.f("fk_refresh_tokens_replaced_by_refresh_tokens"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_refresh_tokens_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_refresh_tokens_family_id"), "refresh_tokens", ["family_id"], unique=False
    )
    op.create_index(
        op.f("ix_refresh_tokens_replaced_by"), "refresh_tokens", ["replaced_by"], unique=False
    )
    op.create_index(
        op.f("ix_refresh_tokens_user_id_expires_at"),
        "refresh_tokens",
        ["user_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name_en", sa.Text(), nullable=False),
        sa.Column("name_ar", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint("code <> 'advisor'", name=op.f("ck_roles_no_advisor")),
        sa.CheckConstraint("code ~ '^[a-z][a-z_]*$'", name=op.f("ck_roles_code_format")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_roles_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_roles_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("code", name=op.f("uq_roles_code")),
    )
    op.create_table(
        "staff_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("employee_number", sa.Text(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_staff_profiles_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_staff_profiles_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_staff_profiles_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_staff_profiles")),
        sa.UniqueConstraint("employee_number", name=op.f("uq_staff_profiles_employee_number")),
    )
    op.create_index(
        op.f("ix_staff_profiles_department_id"), "staff_profiles", ["department_id"], unique=False
    )
    op.create_table(
        "student_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("student_number", sa.Text(), nullable=False),
        sa.Column("program_id", sa.Uuid(), nullable=True),
        sa.Column("admit_semester_id", sa.Uuid(), nullable=True),
        sa.Column("standing", sa.Text(), server_default="good", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "standing IN ('good', 'probation', 'suspended', 'graduated')",
            name=op.f("ck_student_profiles_standing"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_student_profiles_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_student_profiles_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_student_profiles_user_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_student_profiles")),
        sa.UniqueConstraint("student_number", name=op.f("uq_student_profiles_student_number")),
    )
    op.create_index(
        op.f("ix_student_profiles_admit_semester_id"),
        "student_profiles",
        ["admit_semester_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_student_profiles_program_id"), "student_profiles", ["program_id"], unique=False
    )
    op.create_table(
        "user_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "length(provider) > 0 AND length(subject) > 0",
            name=op.f("ck_user_identities_not_blank"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_user_identities_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_user_identities_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_identities_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_identities")),
        sa.UniqueConstraint(
            "provider", "subject", name=op.f("uq_user_identities_provider_subject")
        ),
    )
    op.create_index(
        op.f("ix_user_identities_user_id"), "user_identities", ["user_id"], unique=False
    )
    op.create_table(
        "role_permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_role_permissions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name=op.f("fk_role_permissions_permission_id_permissions"),
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_role_permissions_role_id_roles")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_role_permissions_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_permissions")),
        sa.UniqueConstraint(
            "role_id", "permission_id", name=op.f("uq_role_permissions_role_id_permission_id")
        ),
    )
    op.create_index(
        op.f("ix_role_permissions_permission_id"),
        "role_permissions",
        ["permission_id"],
        unique=False,
    )
    op.create_table(
        "user_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("scope_type", sa.Text(), server_default="global", nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(scope_type = 'global') = (scope_id IS NULL)",
            name=op.f("ck_user_roles_scope_id_matches_scope_type"),
        ),
        sa.CheckConstraint(
            "scope_type IN ('global', 'department', 'section')",
            name=op.f("ck_user_roles_scope_type"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_user_roles_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"], ["users.id"], name=op.f("fk_user_roles_granted_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_user_roles_role_id_roles")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_user_roles_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_roles_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_roles")),
        sa.UniqueConstraint(
            "user_id",
            "role_id",
            "scope_type",
            "scope_id",
            name=op.f("uq_user_roles_user_id_role_id_scope_type_scope_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(op.f("ix_user_roles_granted_by"), "user_roles", ["granted_by"], unique=False)
    op.create_index(op.f("ix_user_roles_role_id"), "user_roles", ["role_id"], unique=False)

    _grants_and_triggers()


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_permissions_reject_kind_change ON permissions")
    op.execute("DROP FUNCTION IF EXISTS app.reject_granted_permission_kind_change()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_role_permissions_reject_service_scope ON role_permissions"
    )
    op.execute("DROP FUNCTION IF EXISTS app.reject_service_permission_grant()")
    for table in TABLES:
        op.execute(drop_updated_at_trigger(table))
    op.drop_index(op.f("ix_user_roles_role_id"), table_name="user_roles")
    op.drop_index(op.f("ix_user_roles_granted_by"), table_name="user_roles")
    op.drop_table("user_roles")
    op.drop_index(op.f("ix_role_permissions_permission_id"), table_name="role_permissions")
    op.drop_table("role_permissions")
    op.drop_index(op.f("ix_user_identities_user_id"), table_name="user_identities")
    op.drop_table("user_identities")
    op.drop_index(op.f("ix_student_profiles_program_id"), table_name="student_profiles")
    op.drop_index(op.f("ix_student_profiles_admit_semester_id"), table_name="student_profiles")
    op.drop_table("student_profiles")
    op.drop_index(op.f("ix_staff_profiles_department_id"), table_name="staff_profiles")
    op.drop_table("staff_profiles")
    op.drop_table("roles")
    op.drop_index(op.f("ix_refresh_tokens_user_id_expires_at"), table_name="refresh_tokens")
    op.drop_index(op.f("ix_refresh_tokens_replaced_by"), table_name="refresh_tokens")
    op.drop_index(op.f("ix_refresh_tokens_family_id"), table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("permissions")
    op.drop_index(op.f("ix_mfa_factors_user_id"), table_name="mfa_factors")
    op.drop_table("mfa_factors")
    op.drop_index(op.f("ix_login_attempts_ip_attempted_at"), table_name="login_attempts")
    op.drop_index(op.f("ix_login_attempts_email_attempted_at"), table_name="login_attempts")
    op.drop_table("login_attempts")
    op.drop_index(op.f("ix_instructor_profiles_department_id"), table_name="instructor_profiles")
    op.drop_table("instructor_profiles")
    op.drop_index(op.f("ix_agent_delegations_user_id_issued_at"), table_name="agent_delegations")
    op.drop_table("agent_delegations")
    op.drop_table("users")
