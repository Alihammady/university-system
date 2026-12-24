"""File uploads for course materials: file name, content type, size and checksum.

Revision ID: 0014_material_files
Revises: 0013_readable_views
"""

import sqlalchemy as sa

from alembic import op

revision = "0014_material_files"
down_revision = "0013_readable_views"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("course_materials", sa.Column("filename", sa.Text(), nullable=True))
    op.add_column("course_materials", sa.Column("content_type", sa.Text(), nullable=True))
    op.add_column("course_materials", sa.Column("size_bytes", sa.BigInteger(), nullable=True))
    op.add_column("course_materials", sa.Column("sha256", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_course_materials_file_details"),
        "course_materials",
        "kind <> 'file' OR (filename IS NOT NULL AND content_type IS NOT NULL "
        "AND size_bytes IS NOT NULL AND sha256 IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f("ck_course_materials_size_positive"),
        "course_materials",
        "size_bytes IS NULL OR size_bytes > 0",
    )
    op.create_check_constraint(
        op.f("ck_course_materials_sha256_format"),
        "course_materials",
        "sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'",
    )


def downgrade() -> None:
    op.execute("DELETE FROM course_materials WHERE kind = 'file'")
    for name in ("sha256_format", "size_positive", "file_details"):
        op.drop_constraint(op.f(f"ck_course_materials_{name}"), "course_materials", type_="check")
    for column in ("sha256", "size_bytes", "content_type", "filename"):
        op.drop_column("course_materials", column)
