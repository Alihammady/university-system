"""Create PostgreSQL extensions and transaction-context helpers.

Revision ID: 0001_database_foundation
Revises:
Create Date: 2026-12-13
"""

from alembic import op

revision = "0001_database_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE SCHEMA IF NOT EXISTS app AUTHORIZATION app_migrator")
    op.execute("REVOKE ALL ON SCHEMA app FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA app TO app_api, app_worker, app_readonly")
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
    op.execute(
        "GRANT EXECUTE ON FUNCTION app.current_user_id() TO app_api, app_worker, app_readonly"
    )
    op.execute("GRANT EXECUTE ON FUNCTION app.has_role(text) TO app_api, app_worker, app_readonly")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app.has_role(text)")
    op.execute("DROP FUNCTION IF EXISTS app.current_user_id()")
    op.execute("DROP SCHEMA IF EXISTS app")
    # Extensions are database infrastructure and may predate this revision; leave them installed.
