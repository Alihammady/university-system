"""Create PostgreSQL extensions, default privileges and transaction-context helpers.

Revision ID: 0001_database_foundation
Revises:
Create Date: 2026-12-13

Extensions: ``citext`` and ``pgcrypto`` are trusted extensions and are created here by
``app_migrator``. ``vector`` (pgvector) is not trusted in PostgreSQL 16, so the privileged
bootstrap (``infra/db/init``) installs it first; ``CREATE EXTENSION IF NOT EXISTS vector`` here is
then a no-op that documents the dependency. Downgrade leaves all three extensions installed
because they are shared database infrastructure that may predate this revision.
"""

from alembic import op

revision = "0001_database_foundation"
down_revision = None
branch_labels = None
depends_on = None

RUNTIME_ROLES = ("app_api", "app_worker")
OPTIONAL_ROLES = ("app_readonly",)


def _grant_to_runtime_roles(privilege_sql: str) -> None:
    """Grant to the required runtime roles, and to optional roles only if they exist."""
    op.execute(f"GRANT {privilege_sql} TO {', '.join(RUNTIME_ROLES)}")
    for role in OPTIONAL_ROLES:
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '{role}') THEN
                    EXECUTE 'GRANT {privilege_sql} TO {role}';
                END IF;
            END
            $$
            """
        )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # PostgreSQL grants EXECUTE on every new function to PUBLIC. Remove that default for all
    # functions app_migrator creates, so each function is callable only by roles it is granted to
    # (ADR-024: e.g. SECURITY DEFINER helpers for app_worker only).
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE app_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    )

    op.execute("CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION app_migrator")
    op.execute("REVOKE ALL ON SCHEMA app FROM PUBLIC")
    _grant_to_runtime_roles("USAGE ON SCHEMA app")

    op.execute(
        """
        CREATE FUNCTION app.current_user_id()
        RETURNS uuid
        LANGUAGE sql
        STABLE
        PARALLEL SAFE
        SET search_path = pg_catalog, app
        AS $$
            SELECT NULLIF(pg_catalog.current_setting('app.current_user_id', true), '')::uuid
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app.has_role(role_code text)
        RETURNS boolean
        LANGUAGE sql
        STABLE
        PARALLEL SAFE
        SET search_path = pg_catalog, app
        AS $$
            SELECT COALESCE(
                role_code = ANY(
                    pg_catalog.string_to_array(
                        NULLIF(pg_catalog.current_setting('app.current_roles', true), ''), ','
                    )
                ),
                false
            )
        $$
        """
    )
    # Trigger function that keeps updated_at current. A trigger can set the column even when the
    # updating role has only column-limited UPDATE (e.g. app_worker on scan_status), and it also
    # covers raw SQL updates. Later migrations attach it with app.core.db.triggers.
    op.execute(
        """
        CREATE FUNCTION app.set_updated_at()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog
        AS $$
        BEGIN
            NEW.updated_at := pg_catalog.now();
            RETURN NEW;
        END
        $$
        """
    )
    # Explicit, in addition to the default privileges above.
    op.execute("REVOKE EXECUTE ON FUNCTION app.current_user_id() FROM PUBLIC")
    op.execute("REVOKE EXECUTE ON FUNCTION app.has_role(text) FROM PUBLIC")
    op.execute("REVOKE EXECUTE ON FUNCTION app.set_updated_at() FROM PUBLIC")
    _grant_to_runtime_roles("EXECUTE ON FUNCTION app.current_user_id()")
    _grant_to_runtime_roles("EXECUTE ON FUNCTION app.has_role(text)")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app.set_updated_at()")
    op.execute("DROP FUNCTION IF EXISTS app.has_role(text)")
    op.execute("DROP FUNCTION IF EXISTS app.current_user_id()")
    op.execute("DROP SCHEMA IF EXISTS app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE app_migrator GRANT EXECUTE ON FUNCTIONS TO PUBLIC"
    )
    # Extensions are database infrastructure and may predate this revision; leave them installed.
