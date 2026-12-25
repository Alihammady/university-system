"""Readable view of files students attach to assignments; the table guide brought up to date.

``readable.submission_files`` shows who uploaded which file to which assignment.
``readable.table_guide`` (revision 0013) now describes course materials and submission files as
they work today: instructors upload material files (0014) and students attach files to their
assignment submissions. The other descriptions are those of revision 0013, read from that file.

Revision ID: 0015_readable_files
Revises: 0014_material_files
"""

import importlib.util
from pathlib import Path

from alembic import op

revision = "0015_readable_files"
down_revision = "0014_material_files"
branch_labels = None
depends_on = None

SUBMISSION_FILES = """
    SELECT u.full_name_en AS student, u.email AS student_email, c.code AS course,
           a.title AS assessment, x.attempt, f.filename, f.size_bytes, f.scan_status,
           f.created_at AS uploaded_at, f.id
    FROM submission_files f JOIN submissions x ON x.id = f.submission_id
    JOIN assessments a ON a.id = x.assessment_id
    JOIN enrollments e ON e.id = x.enrollment_id JOIN users u ON u.id = e.student_user_id
    JOIN sections s ON s.id = a.section_id JOIN courses c ON c.id = s.course_id
"""

UPDATED = {
    "course_materials": "Course materials: links, text and uploaded files.",
    "submission_files": "Files students attached to their assignment submissions.",
}


def _base_descriptions() -> dict[str, str]:
    path = Path(__file__).with_name("0013_readable_views.py")
    spec = importlib.util.spec_from_file_location("readable_views_0013", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return dict(module.DESCRIPTIONS)


def _table_guide(descriptions: dict[str, str]) -> None:
    rows = ", ".join(
        "('{}', '{}', (SELECT count(*) FROM public.{}))".format(
            table, text.replace("'", "''"), table
        )
        for table, text in descriptions.items()
    )
    op.execute(
        "CREATE OR REPLACE VIEW readable.table_guide WITH (security_invoker = true) AS "
        f"SELECT t.table_name, t.description, t.row_count FROM (VALUES {rows}) "
        "AS t(table_name, description, row_count)"
    )


def upgrade() -> None:
    op.execute(
        "CREATE VIEW readable.submission_files WITH (security_invoker = true) AS "
        + SUBMISSION_FILES
    )
    _table_guide({**_base_descriptions(), **UPDATED})


def downgrade() -> None:
    op.execute("DROP VIEW readable.submission_files")
    _table_guide(_base_descriptions())
