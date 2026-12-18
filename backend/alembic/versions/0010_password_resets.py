"""Password reset tokens for university-managed accounts (security.md §2).

Revision ID: 0010_password_resets
Revises: 0009_row_level_security
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.core.db.triggers import create_updated_at_trigger, drop_updated_at_trigger

revision = "0010_password_resets"
down_revision = "0009_row_level_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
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
            "expires_at > created_at",
            name=op.f("ck_password_reset_tokens_expires_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_password_reset_tokens_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_password_reset_tokens_updated_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_password_reset_tokens_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_password_reset_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_password_reset_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_password_reset_tokens_user_id_expires_at"),
        "password_reset_tokens",
        ["user_id", "expires_at"],
        unique=False,
    )
    op.execute(create_updated_at_trigger("password_reset_tokens"))
    # Credentials: the Core API only. No worker or read-only access, and no DELETE (tokens are
    # marked used or revoked, which keeps the history for audit).
    op.execute("GRANT SELECT, INSERT, UPDATE ON password_reset_tokens TO app_api")


def downgrade() -> None:
    op.execute(drop_updated_at_trigger("password_reset_tokens"))
    op.drop_table("password_reset_tokens")
