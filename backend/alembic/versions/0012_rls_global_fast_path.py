"""Row-level security fast path for university-wide grants.

``app.can_read_student_row`` and ``app.can_read_risk`` computed each row's department before
checking a staff member's scope. A university-wide (global) grant covers every department, so
the Core API now passes the roles held globally in ``app.global_roles`` and the checks test it
first. Visibility is unchanged; LMS-wide analytics no longer cost a department lookup per row.

Revision ID: 0012_rls_global_fast_path
Revises: 0011_lms
"""

from alembic import op

revision = "0012_rls_global_fast_path"
down_revision = "0011_lms"
branch_labels = None
depends_on = None

HAS_GLOBAL_ROLE = """
CREATE FUNCTION app.has_global_role(role_code text)
RETURNS boolean
LANGUAGE sql
STABLE
PARALLEL SAFE
SET search_path = pg_catalog, app
AS $$
    SELECT COALESCE(
        role_code = ANY(
            pg_catalog.string_to_array(
                NULLIF(pg_catalog.current_setting('app.global_roles', true), ''), ','
            )
        ),
        false
    ) AND app.has_role(role_code)
$$
"""

STUDENT_ROW = """
CREATE OR REPLACE FUNCTION app.can_read_student_row(student_user_id uuid, section_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $$
    SELECT app.current_user_id() IS NOT NULL AND (
        {fast}
        (app.has_role('student') AND student_user_id = app.current_user_id())
        OR (section_id IS NOT NULL AND app.teaches_section(section_id))
        OR app.in_role_scope('dept_head', app.row_department(student_user_id, section_id))
        OR app.in_role_scope('registrar', app.row_department(student_user_id, section_id))
        OR app.in_role_scope('admin', app.row_department(student_user_id, section_id))
    )
$$
"""
RISK_ROW = """
CREATE OR REPLACE FUNCTION app.can_read_risk(student_user_id uuid, section_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $$
    SELECT app.current_user_id() IS NOT NULL AND (
        {fast}
        (section_id IS NOT NULL AND app.teaches_section(section_id))
        OR app.in_role_scope('registrar', app.row_department(student_user_id, section_id))
    )
$$
"""
STUDENT_FAST = (
    "app.has_global_role('admin') OR app.has_global_role('registrar') "
    "OR app.has_global_role('dept_head') OR"
)
RISK_FAST = "app.has_global_role('registrar') OR"

# The same fast path in the policies themselves: has_global_role() is plain SQL, so it is cheap
# per row and rows visible through a global grant never call the SECURITY DEFINER functions.
STAFF = (
    "app.has_global_role('admin') OR app.has_global_role('registrar') OR "
    "app.has_global_role('dept_head')"
)
POLICIES = {
    "enrollments": (STAFF, "app.can_read_student_row(student_user_id, section_id)"),
    "final_grades": (STAFF, "app.can_read_enrollment(enrollment_id)"),
    "scores": (STAFF, "app.can_read_enrollment(enrollment_id)"),
    "submissions": (STAFF, "app.can_read_enrollment(enrollment_id)"),
    "attendance_records": (STAFF, "app.can_read_enrollment(enrollment_id)"),
    "item_progress": (STAFF, "app.can_read_enrollment(enrollment_id)"),
    "risk_predictions": (
        "app.has_global_role('registrar')",
        "app.can_read_risk(student_user_id, section_id)",
    ),
    "risk_alerts": (
        "app.has_global_role('registrar')",
        "app.can_read_risk_prediction(risk_prediction_id)",
    ),
}


def _policies(fast: bool) -> None:
    for table, (shortcut, check) in POLICIES.items():
        visible = f"({shortcut}) OR {check}" if fast else check
        op.execute(f"ALTER POLICY {table}_api_select ON {table} USING ({visible})")
        op.execute(f"ALTER POLICY {table}_api_update ON {table} USING ({visible})")


def upgrade() -> None:
    op.execute(HAS_GLOBAL_ROLE)
    op.execute("REVOKE EXECUTE ON FUNCTION app.has_global_role(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app.has_global_role(text) TO app_api")
    op.execute(STUDENT_ROW.format(fast=STUDENT_FAST))
    op.execute(RISK_ROW.format(fast=RISK_FAST))
    _policies(fast=True)


def downgrade() -> None:
    _policies(fast=False)
    op.execute(STUDENT_ROW.format(fast=""))
    op.execute(RISK_ROW.format(fast=""))
    op.execute("DROP FUNCTION IF EXISTS app.has_global_role(text)")
