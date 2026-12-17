"""Row-level security on the sensitive academic and risk tables (Phase 3 PR 9).

docs/database.md §4 rule 5, docs/security.md §3.3, task §4.2, §4.3 and §10 item 9. RLS is
defence in depth behind the service-layer checks: a missed check still cannot return another
student's records.

Tables (ENABLE and FORCE ROW LEVEL SECURITY): enrollments, final_grades, scores, submissions,
attendance_records, risk_predictions, risk_alerts.

Policies:
- app_api, SELECT and UPDATE: a row is visible when the session context
  (app.current_user_id, app.current_roles) allows it:
  - student: own rows (never risk rows, Q-07);
  - instructor: rows of sections they teach (risk rows too, Q-11);
  - dept_head and admin: rows whose department is within an active, unexpired grant of that
    role (global grants cover every department); never risk rows;
  - registrar: rows within the registrar grant's scope, risk rows included.
  A session with no context sees nothing. app.actor_kind = 'system' grants app_api nothing.
- app_api, INSERT: allowed. Writes are authorized by the service layer (for example the
  worker-requested waitlist promotion, which runs as a system action); RLS protects reads.
- app_worker, SELECT on the tables it is granted (enrollments, final_grades) when
  app.actor_kind = 'system' (ADR-024).
- app_migrator: unrestricted (it owns the tables and is never used by a running service).
- app_readonly: no policy, so it sees no rows of these tables.

The resolver functions are SECURITY DEFINER (owned by app_migrator, fixed search_path) because
they look up an enrollment or prediction that is itself behind RLS. They only return a boolean
for the current session context.

Revision ID: 0009_row_level_security
Revises: 0008_ml_results
Create Date: 2026-12-18 01:30:00
"""

from alembic import op

revision = "0009_row_level_security"
down_revision = "0008_ml_results"
branch_labels = None
depends_on = None

ENROLLMENT_TABLES = ("final_grades", "scores", "submissions", "attendance_records")
RLS_TABLES = ("enrollments", *ENROLLMENT_TABLES, "risk_predictions", "risk_alerts")
WORKER_SYSTEM_TABLES = ("enrollments", "final_grades")

FUNCTIONS = (
    """
    CREATE FUNCTION app.in_role_scope(role_code text, department_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    PARALLEL SAFE
    SET search_path = pg_catalog, app
    AS $$
        SELECT app.has_role(role_code) AND EXISTS (
            SELECT 1
            FROM public.user_roles ur
            JOIN public.roles r ON r.id = ur.role_id
            WHERE ur.user_id = app.current_user_id()
              AND r.code = role_code
              AND (ur.expires_at IS NULL OR ur.expires_at > pg_catalog.now())
              AND (
                  ur.scope_type = 'global'
                  OR (ur.scope_type = 'department' AND ur.scope_id = in_role_scope.department_id)
              )
        )
    $$
    """,
    """
    CREATE FUNCTION app.row_department(student_user_id uuid, section_id uuid)
    RETURNS uuid
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = pg_catalog, public
    AS $$
        SELECT COALESCE(
            (SELECT c.department_id FROM public.sections s
             JOIN public.courses c ON c.id = s.course_id
             WHERE s.id = row_department.section_id),
            (SELECT p.department_id FROM public.student_profiles sp
             JOIN public.programs p ON p.id = sp.program_id
             WHERE sp.user_id = row_department.student_user_id)
        )
    $$
    """,
    """
    CREATE FUNCTION app.can_read_student_row(student_user_id uuid, section_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = pg_catalog, app
    AS $$
        SELECT app.current_user_id() IS NOT NULL AND (
            (app.has_role('student') AND student_user_id = app.current_user_id())
            OR (section_id IS NOT NULL AND app.teaches_section(section_id))
            OR app.in_role_scope('dept_head', app.row_department(student_user_id, section_id))
            OR app.in_role_scope('registrar', app.row_department(student_user_id, section_id))
            OR app.in_role_scope('admin', app.row_department(student_user_id, section_id))
        )
    $$
    """,
    """
    CREATE FUNCTION app.can_read_enrollment(enrollment_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = pg_catalog, app
    AS $$
        SELECT COALESCE(
            (SELECT app.can_read_student_row(e.student_user_id, e.section_id)
             FROM public.enrollments e WHERE e.id = can_read_enrollment.enrollment_id),
            false
        )
    $$
    """,
    # Q-07: students never see risk. Q-11: instructors see their own sections.
    """
    CREATE FUNCTION app.can_read_risk(student_user_id uuid, section_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = pg_catalog, app
    AS $$
        SELECT app.current_user_id() IS NOT NULL AND (
            (section_id IS NOT NULL AND app.teaches_section(section_id))
            OR app.in_role_scope('registrar', app.row_department(student_user_id, section_id))
        )
    $$
    """,
    """
    CREATE FUNCTION app.can_read_risk_prediction(risk_prediction_id uuid)
    RETURNS boolean
    LANGUAGE sql
    STABLE
    SECURITY DEFINER
    SET search_path = pg_catalog, app
    AS $$
        SELECT COALESCE(
            (SELECT app.can_read_risk(p.student_user_id, p.section_id)
             FROM public.risk_predictions p WHERE p.id = can_read_risk_prediction.risk_prediction_id),
            false
        )
    $$
    """,
)
FUNCTION_SIGNATURES = (
    "app.can_read_risk_prediction(uuid)",
    "app.can_read_risk(uuid, uuid)",
    "app.can_read_enrollment(uuid)",
    "app.can_read_student_row(uuid, uuid)",
    "app.row_department(uuid, uuid)",
    "app.in_role_scope(text, uuid)",
)

VISIBILITY = {
    "enrollments": "app.can_read_student_row(student_user_id, section_id)",
    "final_grades": "app.can_read_enrollment(enrollment_id)",
    "scores": "app.can_read_enrollment(enrollment_id)",
    "submissions": "app.can_read_enrollment(enrollment_id)",
    "attendance_records": "app.can_read_enrollment(enrollment_id)",
    "risk_predictions": "app.can_read_risk(student_user_id, section_id)",
    "risk_alerts": "app.can_read_risk_prediction(risk_prediction_id)",
}


def upgrade() -> None:
    for function in FUNCTIONS:
        op.execute(function)
    for signature in FUNCTION_SIGNATURES:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO app_api")
    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_migrator_all ON {table} TO app_migrator "
            "USING (true) WITH CHECK (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_api_select ON {table} FOR SELECT TO app_api "
            f"USING ({VISIBILITY[table]})"
        )
        op.execute(
            f"CREATE POLICY {table}_api_update ON {table} FOR UPDATE TO app_api "
            f"USING ({VISIBILITY[table]}) WITH CHECK (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_api_insert ON {table} FOR INSERT TO app_api WITH CHECK (true)"
        )
    for table in WORKER_SYSTEM_TABLES:
        op.execute(
            f"CREATE POLICY {table}_worker_system ON {table} FOR SELECT TO app_worker "
            "USING (pg_catalog.current_setting('app.actor_kind', true) = 'system')"
        )


def downgrade() -> None:
    for table in WORKER_SYSTEM_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_worker_system ON {table}")
    for table in reversed(RLS_TABLES):
        for suffix in ("api_insert", "api_update", "api_select", "migrator_all"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{suffix} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    for signature in FUNCTION_SIGNATURES:
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")
