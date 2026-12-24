"""Readable views and table descriptions, for people browsing the database.

The tables use UUID keys, which are hard to read in a database tool. The ``readable`` schema adds
views that show names, emails, course codes and titles next to each record, and
``readable.table_guide`` describes every main table in one line. Nothing in the existing schema
changes.

The views use ``security_invoker``, so they apply the querying user's own privileges and
row-level security. No application role is granted access: they are for administrators browsing
with the ``postgres`` account (for example in Adminer).

Revision ID: 0013_readable_views
Revises: 0012_rls_global_fast_path
"""

from alembic import op

revision = "0013_readable_views"
down_revision = "0012_rls_global_fast_path"
branch_labels = None
depends_on = None

PERSON = "COALESCE(NULLIF({u}.full_name_en, ''), {u}.email)"

VIEWS: dict[str, str] = {
    # People
    "users": """
        SELECT u.full_name_en AS name, u.full_name_ar AS name_arabic, u.email,
               COALESCE(sp.student_number, ip.employee_number, st.employee_number) AS university_id,
               (SELECT string_agg(r.code, ', ' ORDER BY r.code) FROM user_roles ur
                JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = u.id) AS roles,
               u.status, u.preferred_locale AS language, u.last_login_at, u.created_at, u.id
        FROM users u
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        LEFT JOIN instructor_profiles ip ON ip.user_id = u.id
        LEFT JOIN staff_profiles st ON st.user_id = u.id
        WHERE u.deleted_at IS NULL
    """,
    "students": """
        SELECT u.full_name_en AS name, u.email, sp.student_number, p.code AS program,
               p.name_en AS program_name, d.code AS department, sp.standing, u.status,
               (SELECT count(*) FROM enrollments e WHERE e.student_user_id = u.id
                AND e.status = 'enrolled') AS current_enrollments, u.id
        FROM student_profiles sp JOIN users u ON u.id = sp.user_id
        LEFT JOIN programs p ON p.id = sp.program_id
        LEFT JOIN departments d ON d.id = p.department_id
        WHERE sp.deleted_at IS NULL
    """,
    "instructors": """
        SELECT u.full_name_en AS name, u.email, ip.employee_number, d.code AS department,
               ip.title, u.status,
               (SELECT string_agg(c.code || '-' || s.section_code, ', ' ORDER BY c.code)
                FROM section_instructors si JOIN sections s ON s.id = si.section_id
                JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
                JOIN courses c ON c.id = s.course_id
                WHERE si.instructor_user_id = u.id) AS teaching_now, u.id
        FROM instructor_profiles ip JOIN users u ON u.id = ip.user_id
        LEFT JOIN departments d ON d.id = ip.department_id
        WHERE ip.deleted_at IS NULL
    """,
    # Courses
    "courses": """
        SELECT c.code, c.title_en AS title, c.title_ar AS title_arabic, d.code AS department,
               c.credits, (SELECT count(*) FROM sections s WHERE s.course_id = c.id) AS offerings,
               c.id
        FROM courses c LEFT JOIN departments d ON d.id = c.department_id
        WHERE c.deleted_at IS NULL
    """,
    "course_offerings": """
        SELECT t.code AS semester, c.code AS course, c.title_en AS title, s.section_code AS section,
               (SELECT string_agg({person}, ', ') FROM section_instructors si
                JOIN users iu ON iu.id = si.instructor_user_id WHERE si.section_id = s.id)
                AS instructors,
               s.enrolled_count AS enrolled, s.capacity, s.status, t.status AS semester_status,
               s.id
        FROM sections s JOIN courses c ON c.id = s.course_id
        JOIN semesters t ON t.id = s.semester_id
    """.replace("{person}", PERSON.format(u="iu")),
    "enrollments": """
        SELECT u.full_name_en AS student, u.email AS student_email, sp.student_number,
               t.code AS semester, c.code AS course, c.title_en AS course_title,
               s.section_code AS section, e.status, e.source, e.enrolled_at, e.id
        FROM enrollments e JOIN users u ON u.id = e.student_user_id
        LEFT JOIN student_profiles sp ON sp.user_id = u.id
        JOIN sections s ON s.id = e.section_id JOIN courses c ON c.id = s.course_id
        JOIN semesters t ON t.id = s.semester_id
    """,
    "final_grades": """
        SELECT u.full_name_en AS student, u.email AS student_email, t.code AS semester,
               c.code AS course, c.title_en AS course_title, g.letter, g.numeric_score,
               g.grade_points, g.status, g.version, g.published_at, g.id
        FROM final_grades g JOIN enrollments e ON e.id = g.enrollment_id
        JOIN users u ON u.id = e.student_user_id
        JOIN sections s ON s.id = e.section_id JOIN courses c ON c.id = s.course_id
        JOIN semesters t ON t.id = s.semester_id
    """,
    # Learning content
    "course_content": """
        SELECT c.code AS course, s.section_code AS section, t.code AS semester,
               m.position AS module_no, m.title AS module, m.status AS module_status,
               m.unlock_at, i.position AS item_no, i.kind, i.title AS item, i.required,
               i.estimated_minutes, i.id AS item_id
        FROM course_modules m JOIN sections s ON s.id = m.section_id
        JOIN courses c ON c.id = s.course_id JOIN semesters t ON t.id = s.semester_id
        LEFT JOIN module_items i ON i.module_id = m.id AND i.deleted_at IS NULL
        WHERE m.deleted_at IS NULL
    """,
    "learning_progress": """
        SELECT u.full_name_en AS student, u.email AS student_email, c.code AS course,
               m.title AS module, i.title AS item, i.kind, p.first_viewed_at, p.last_viewed_at,
               p.completed_at, p.id
        FROM item_progress p JOIN enrollments e ON e.id = p.enrollment_id
        JOIN users u ON u.id = e.student_user_id
        JOIN module_items i ON i.id = p.item_id JOIN course_modules m ON m.id = i.module_id
        JOIN sections s ON s.id = m.section_id JOIN courses c ON c.id = s.course_id
    """,
    # Assessments
    "assessments": """
        SELECT c.code AS course, s.section_code AS section, t.code AS semester, a.type,
               a.title, a.status, a.opens_at, a.due_at, a.max_points, a.max_attempts,
               a.time_limit_minutes, a.draw_count AS questions_per_attempt,
               (SELECT count(*) FROM submissions x WHERE x.assessment_id = a.id
                AND x.status <> 'in_progress') AS submissions, a.id
        FROM assessments a JOIN sections s ON s.id = a.section_id
        JOIN courses c ON c.id = s.course_id JOIN semesters t ON t.id = s.semester_id
    """,
    "submissions": """
        SELECT u.full_name_en AS student, u.email AS student_email, c.code AS course,
               a.title AS assessment, a.type, x.attempt, x.status, x.submitted_at,
               x.auto_score, x.manual_score, a.max_points, x.feedback,
               gu.full_name_en AS graded_by, x.graded_at, x.id
        FROM submissions x JOIN assessments a ON a.id = x.assessment_id
        JOIN enrollments e ON e.id = x.enrollment_id JOIN users u ON u.id = e.student_user_id
        JOIN sections s ON s.id = a.section_id JOIN courses c ON c.id = s.course_id
        LEFT JOIN users gu ON gu.id = x.graded_by
    """,
    "question_bank": """
        SELECT c.code AS course, b.title AS bank, ou.full_name_en AS owner, q.type, q.prompt,
               q.difficulty, array_to_string(q.tags, ', ') AS tags, q.points, q.id
        FROM bank_questions q JOIN question_banks b ON b.id = q.bank_id
        JOIN courses c ON c.id = b.course_id JOIN users ou ON ou.id = b.owner_user_id
        WHERE q.deleted_at IS NULL AND b.deleted_at IS NULL
    """,
    "attendance": """
        SELECT u.full_name_en AS student, u.email AS student_email, c.code AS course,
               s.section_code AS section, a.meeting_date, r.status, r.id
        FROM attendance_records r JOIN attendance_sessions a ON a.id = r.attendance_session_id
        JOIN enrollments e ON e.id = r.enrollment_id JOIN users u ON u.id = e.student_user_id
        JOIN sections s ON s.id = a.section_id JOIN courses c ON c.id = s.course_id
    """,
    # Community
    "forum_posts": """
        SELECT c.code AS course, ft.title AS topic, au.full_name_en AS author,
               au.email AS author_email, p.body, p.created_at, (p.deleted_at IS NOT NULL)
               AS removed, p.id
        FROM forum_posts p JOIN forum_topics ft ON ft.id = p.topic_id
        JOIN sections s ON s.id = ft.section_id JOIN courses c ON c.id = s.course_id
        JOIN users au ON au.id = p.author_user_id
    """,
    "messages": """
        SELECT th.subject, c.code AS course, au.full_name_en AS sender, au.email AS sender_email,
               (SELECT string_agg({person}, ', ') FROM thread_participants tp
                JOIN users pu ON pu.id = tp.user_id
                WHERE tp.thread_id = th.id AND tp.user_id <> m.author_user_id) AS recipients,
               m.body, m.created_at, m.id
        FROM messages m JOIN message_threads th ON th.id = m.thread_id
        JOIN users au ON au.id = m.author_user_id
        LEFT JOIN sections s ON s.id = th.section_id LEFT JOIN courses c ON c.id = s.course_id
    """.replace("{person}", PERSON.format(u="pu")),
    # Administration
    "academic_requests": """
        SELECT u.full_name_en AS student, u.email AS student_email, r.type, r.status,
               r.current_step, r.created_at, r.updated_at, r.id
        FROM academic_requests r JOIN users u ON u.id = r.student_user_id
    """,
    "audit_log": """
        SELECT l.occurred_at, au.full_name_en AS actor, au.email AS actor_email, l.actor_kind,
               l.action, l.target_type, l.target_id, l.ip, l.id
        FROM audit_log l LEFT JOIN users au ON au.id = l.actor_user_id
    """,
}

DESCRIPTIONS: dict[str, str] = {
    "users": "Everyone who can sign in: name, email, password hash, language, status.",
    "roles": "Roles (student, instructor, admin, registrar, dept_head).",
    "permissions": "Permission codes checked by the Core API.",
    "role_permissions": "Which permissions each role has.",
    "user_roles": "Which roles each user has, optionally scoped to a department.",
    "student_profiles": "Student details: student number, program, standing.",
    "instructor_profiles": "Instructor details: employee number, department, title.",
    "staff_profiles": "Administration and registrar staff details.",
    "refresh_tokens": "Signed-in sessions (hashed refresh tokens).",
    "password_reset_tokens": "Single-use password reset links (hashed).",
    "login_attempts": "Sign-in attempts, for the lockout after repeated failures.",
    "departments": "Academic departments.",
    "programs": "Degree programs and their credit rules.",
    "courses": "Course catalogue: code, title, credits.",
    "course_prerequisites": "Courses that must be passed before another course.",
    "semesters": "Terms such as 2026-FA, with dates and status.",
    "academic_calendar_events": "Key dates: classes start, add/drop, exams, grades due.",
    "registration_windows": "When students may enroll for a semester.",
    "sections": "Course offerings: a course in a semester, with capacity and instructors.",
    "section_instructors": "Who teaches each course offering.",
    "section_meetings": "Weekly class times and rooms.",
    "rooms": "Classrooms and capacities.",
    "enrollments": "Students enrolled in course offerings.",
    "waitlist_entries": "Students waiting for a seat.",
    "registration_holds": "Holds that block enrollment.",
    "course_modules": "LMS: modules (weeks/units) of a course offering.",
    "module_items": "LMS: lessons inside a module (page, link, video, material, assessment).",
    "item_progress": "LMS: which lessons each student viewed or completed.",
    "course_materials": "Course materials (links and text).",
    "announcements": "Announcements to a course offering or everyone.",
    "assessments": "Assignments and quizzes, with dates, points and attempt rules.",
    "quiz_questions": "Questions of each quiz (answers never sent to students early).",
    "question_banks": "LMS: reusable question banks per course.",
    "bank_questions": "LMS: questions in a question bank.",
    "submissions": "Student attempts and submissions, scores and feedback.",
    "attendance_sessions": "Class meetings where attendance was taken.",
    "attendance_records": "Each student's attendance at a class meeting.",
    "grade_items": "Gradebook columns and their weights.",
    "scores": "Students' scores per gradebook column.",
    "final_grades": "Final course grades (versioned; amendments keep history).",
    "grade_change_requests": "Requests to change a published grade.",
    "academic_requests": "Student requests (petitions) and their routing.",
    "request_steps": "Each approval step of a student request.",
    "approvals": "Approvals for sensitive operations.",
    "forum_topics": "LMS: discussion topics per course offering.",
    "forum_posts": "LMS: replies in discussion topics.",
    "message_threads": "LMS: private conversations.",
    "thread_participants": "LMS: who is in each conversation and what they have read.",
    "messages": "LMS: messages in private conversations.",
    "notifications": "In-app notifications.",
    "audit_log": "Who did what and when (append-only, partitioned by month).",
    "risk_alerts": "Insights preview: risk alerts (synthetic data, advisory only).",
    "course_recommendations": "Insights preview: suggested courses (synthetic data).",
    "risk_predictions": "Insights preview: risk scores (synthetic data, advisory only).",
    "ml_models": "Insights preview: registered ML model versions.",
    "academic_settings": "Institution-wide settings (credit limits, attendance threshold).",
    "grade_scales": "Grade scales (letter grade boundaries).",
    "grade_scale_entries": "Letter grades and grade points of each scale.",
    "approval_policies": "Which operations need approval, and by whom.",
    "request_routes": "Who handles each step of each request type.",
    "outbox": "Domain events recorded for background processing.",
    "outbox_receipts": "Future: events processed by the background worker.",
    "idempotency_keys": "Stored responses so a repeated submit is not applied twice.",
    "submission_files": "Future: uploaded submission files (uploads not built yet).",
    "mfa_factors": "Future: two-factor sign-in (not built yet).",
    "user_identities": "Future: single sign-on identities (not built yet).",
    "agent_delegations": "Future AI assistants: what an assistant may do for a user.",
    "agent_conversations": "Future AI assistants: conversations.",
    "agent_messages": "Future AI assistants: conversation messages.",
    "agent_actions": "Future AI assistants: tool calls made.",
    "ai_proposals": "Future AI assistants: changes proposed for a person to confirm.",
    "ai_settings": "Future AI assistants: switches and spending limits.",
    "llm_usage": "Future AI assistants: model usage and cost ledger.",
    "policy_documents": "Future AI assistants: policy documents for answers.",
    "policy_chunks": "Future AI assistants: searchable pieces of policy documents.",
    "material_chunks": "Future AI assistants: searchable pieces of course materials.",
}


def upgrade() -> None:
    op.execute("CREATE SCHEMA readable")
    op.execute("REVOKE ALL ON SCHEMA readable FROM PUBLIC")
    op.execute(
        "COMMENT ON SCHEMA readable IS 'Readable views (names and emails instead of IDs) for "
        "browsing the database. Not used by the application.'"
    )
    for name, query in VIEWS.items():
        op.execute(f"CREATE VIEW readable.{name} WITH (security_invoker = true) AS {query}")
    rows = ", ".join(
        "('{}', '{}', (SELECT count(*) FROM public.{}))".format(
            table, text.replace("'", "''"), table
        )
        for table, text in DESCRIPTIONS.items()
    )
    op.execute(
        "CREATE VIEW readable.table_guide WITH (security_invoker = true) AS "
        f"SELECT t.table_name, t.description, t.row_count FROM (VALUES {rows}) "
        "AS t(table_name, description, row_count)"
    )


def downgrade() -> None:
    op.execute("DROP SCHEMA readable CASCADE")
