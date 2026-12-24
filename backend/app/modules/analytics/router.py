"""Learning analytics (ADR-025). Rule-based indicators computed from activity; no ML.

Row-level security still applies to every query, so a department head's totals cover their
department only and private messages are never counted.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import text

from app.core.deps import Actor, Session, require
from app.core.errors import ApiError
from app.modules.learning.router import ITEM_STATE, percent
from app.modules.scheduling.router import teaches

router = APIRouter(tags=["analytics"])
STAFF_ROLES = ("admin", "registrar", "dept_head")
# A student needs attention when any of these holds (shown with the reasons).
LOW_PROGRESS_PCT = 50
LOW_ATTENDANCE_PCT = 75
MISSING_LIMIT = 2

STUDENTS_SQL = f"""
WITH roster AS (
    SELECT e.id AS enrollment_id, u.id AS user_id, u.full_name_en, u.full_name_ar,
           p.student_number
    FROM enrollments e JOIN users u ON u.id = e.student_user_id
    LEFT JOIN student_profiles p ON p.user_id = u.id
    WHERE e.section_id = :s AND e.status IN ('enrolled', 'completed')
), items AS (
    {ITEM_STATE} WHERE e.section_id = :s
), best AS (
    SELECT x.enrollment_id, x.assessment_id,
           max(COALESCE(x.manual_score, x.auto_score)) AS score
    FROM submissions x JOIN assessments a ON a.id = x.assessment_id
    WHERE a.section_id = :s AND x.status <> 'in_progress' GROUP BY 1, 2
)
SELECT r.*,
       (SELECT count(*) FILTER (WHERE i.required) FROM items i
        WHERE i.enrollment_id = r.enrollment_id) AS required_items,
       (SELECT count(*) FILTER (WHERE i.required AND i.done) FROM items i
        WHERE i.enrollment_id = r.enrollment_id) AS completed_items,
       (SELECT round(100 * avg(b.score / a.max_points)) FROM best b
        JOIN assessments a ON a.id = b.assessment_id
        WHERE b.enrollment_id = r.enrollment_id AND b.score IS NOT NULL) AS avg_score_pct,
       (SELECT count(*) FROM assessments a WHERE a.section_id = :s AND a.status = 'published'
        AND a.due_at < now() AND NOT EXISTS (SELECT 1 FROM best b
            WHERE b.enrollment_id = r.enrollment_id AND b.assessment_id = a.id)) AS missing,
       (SELECT round(100 * avg(CASE WHEN ar.status IN ('present', 'late', 'excused')
                                    THEN 1.0 ELSE 0 END))
        FROM attendance_records ar WHERE ar.enrollment_id = r.enrollment_id) AS attendance_pct,
       GREATEST(
           (SELECT max(ip.last_viewed_at) FROM item_progress ip
            WHERE ip.enrollment_id = r.enrollment_id),
           (SELECT max(x.submitted_at) FROM submissions x
            WHERE x.enrollment_id = r.enrollment_id)
       ) AS last_activity_at
FROM roster r ORDER BY r.full_name_en
"""


@router.get("/sections/{section_id}/analytics")
async def section_analytics(
    section_id: UUID, session: Session, actor: Actor = require("analytics:read")
):
    """Progress, scores, attendance and engagement for one course offering."""
    if not await teaches(session, actor, section_id) and not any(
        actor.has_role(role) for role in STAFF_ROLES
    ):
        raise ApiError(403, "forbidden")
    students = []
    for r in await session.execute(text(STUDENTS_SQL), {"s": section_id}):
        row = dict(r._mapping)
        row["progress_pct"] = percent(r.completed_items, r.required_items)
        reasons = []
        if r.required_items and row["progress_pct"] < LOW_PROGRESS_PCT:
            reasons.append("low_progress")
        if r.attendance_pct is not None and r.attendance_pct < LOW_ATTENDANCE_PCT:
            reasons.append("low_attendance")
        if r.missing >= MISSING_LIMIT:
            reasons.append("missing_work")
        row["attention"] = reasons
        students.append(row)
    assessments = await session.execute(
        text(
            """
            SELECT a.id, a.title, a.type, a.due_at, a.max_points,
                   count(DISTINCT x.enrollment_id) FILTER (WHERE x.status <> 'in_progress')
                       AS submitted,
                   round(100 * avg(COALESCE(x.manual_score, x.auto_score) / a.max_points)
                         FILTER (WHERE x.status <> 'in_progress')) AS avg_score_pct,
                   count(*) FILTER (WHERE x.submitted_at > x.deadline_at) AS late
            FROM assessments a LEFT JOIN submissions x ON x.assessment_id = a.id
            WHERE a.section_id = :s AND a.status = 'published'
            GROUP BY a.id ORDER BY a.due_at NULLS LAST
            """
        ),
        {"s": section_id},
    )
    modules = await session.execute(
        text(
            """
            SELECT m.id, m.title, m.position,
                   count(DISTINCT i.id) FILTER (WHERE i.required) AS required_items,
                   count(p.id) FILTER (WHERE i.required AND p.completed_at IS NOT NULL)
                       AS completions
            FROM course_modules m
            LEFT JOIN module_items i ON i.module_id = m.id AND i.deleted_at IS NULL
                 AND i.kind <> 'assessment'
            LEFT JOIN item_progress p ON p.item_id = i.id
            WHERE m.section_id = :s AND m.deleted_at IS NULL AND m.status = 'published'
            GROUP BY m.id ORDER BY m.position
            """
        ),
        {"s": section_id},
    )
    count = len(students)
    module_rows = []
    for m in modules:
        row = dict(m._mapping)
        possible = m.required_items * count
        row["completion_pct"] = percent(m.completions, possible) if possible else None
        module_rows.append(row)
    buckets = {"0-24": 0, "25-49": 0, "50-74": 0, "75-100": 0}
    for s in students:
        p = s["progress_pct"]
        key = "0-24" if p < 25 else "25-49" if p < 50 else "50-74" if p < 75 else "75-100"
        buckets[key] += 1

    def mean(key: str) -> int | None:
        values = [s[key] for s in students if s[key] is not None]
        return round(sum(values) / len(values)) if values else None

    return {
        "summary": {
            "students": count,
            "avg_progress_pct": mean("progress_pct"),
            "avg_score_pct": mean("avg_score_pct"),
            "avg_attendance_pct": mean("attendance_pct"),
            "needs_attention": sum(1 for s in students if s["attention"]),
            "progress_buckets": buckets,
        },
        "assessments": [dict(r._mapping) for r in assessments],
        "modules": module_rows,
        "students": students,
        "rules": {
            "low_progress_pct": LOW_PROGRESS_PCT,
            "low_attendance_pct": LOW_ATTENDANCE_PCT,
            "missing_limit": MISSING_LIMIT,
        },
    }


@router.get("/admin/analytics")
async def lms_analytics(session: Session, actor: Actor = require("analytics:read")):
    """LMS-wide activity for administrators, registrars and department heads."""
    if not any(actor.has_role(role) for role in STAFF_ROLES):
        raise ApiError(403, "forbidden")
    totals = (
        await session.execute(
            text(
                """
                SELECT
                  (SELECT count(DISTINCT e.student_user_id) FROM enrollments e
                   JOIN sections s ON s.id = e.section_id
                   JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
                   WHERE e.status = 'enrolled') AS active_students,
                  (SELECT count(*) FROM sections s JOIN semesters t ON t.id = s.semester_id
                   AND t.status = 'active') AS active_offerings,
                  (SELECT count(*) FROM enrollments e JOIN sections s ON s.id = e.section_id
                   JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
                   WHERE e.status = 'enrolled') AS active_enrollments,
                  (SELECT count(*) FROM users WHERE last_login_at > now() - interval '7 days')
                   AS users_active_7d,
                  (SELECT count(*) FROM course_modules WHERE status = 'published'
                   AND deleted_at IS NULL) AS published_modules,
                  (SELECT count(*) FROM module_items WHERE deleted_at IS NULL) AS content_items,
                  (SELECT count(*) FROM question_banks WHERE deleted_at IS NULL) AS question_banks,
                  (SELECT count(*) FROM forum_posts WHERE created_at > now() - interval '7 days')
                   AS forum_posts_7d,
                  (SELECT count(*) FROM item_progress
                   WHERE completed_at > now() - interval '7 days') AS completions_7d
                """
            )
        )
    ).one()
    weekly = await session.execute(
        text(
            """
            WITH weeks AS (
                SELECT generate_series(date_trunc('week', now()) - interval '7 weeks',
                                       date_trunc('week', now()), interval '1 week') AS week
            ), submitted AS (
                SELECT date_trunc('week', submitted_at) AS week, count(*) AS n FROM submissions
                WHERE submitted_at >= date_trunc('week', now()) - interval '7 weeks' GROUP BY 1
            ), completed AS (
                SELECT date_trunc('week', completed_at) AS week, count(*) AS n FROM item_progress
                WHERE completed_at >= date_trunc('week', now()) - interval '7 weeks' GROUP BY 1
            ), posted AS (
                SELECT date_trunc('week', created_at) AS week, count(*) AS n FROM forum_posts
                WHERE created_at >= date_trunc('week', now()) - interval '7 weeks' GROUP BY 1
            )
            SELECT to_char(w.week, 'YYYY-MM-DD') AS week, COALESCE(s.n, 0) AS submissions,
                   COALESCE(c.n, 0) AS completions, COALESCE(p.n, 0) AS posts
            FROM weeks w LEFT JOIN submitted s ON s.week = w.week
            LEFT JOIN completed c ON c.week = w.week LEFT JOIN posted p ON p.week = w.week
            ORDER BY w.week
            """
        )
    )
    offerings = await session.execute(
        text(
            """
            SELECT s.id AS section_id, c.code AS course_code, s.section_code,
                   c.title_en AS course_title_en, c.title_ar AS course_title_ar,
                   (SELECT count(*) FROM enrollments e WHERE e.section_id = s.id
                    AND e.status = 'enrolled') AS students,
                   (SELECT count(*) FROM course_modules m WHERE m.section_id = s.id
                    AND m.status = 'published' AND m.deleted_at IS NULL) AS modules,
                   (SELECT count(*) FROM submissions x JOIN assessments a ON a.id = x.assessment_id
                    WHERE a.section_id = s.id AND x.submitted_at > now() - interval '14 days')
                    + (SELECT count(*) FROM forum_posts f JOIN forum_topics ft ON ft.id = f.topic_id
                       WHERE ft.section_id = s.id AND f.created_at > now() - interval '14 days')
                    + (SELECT count(*) FROM item_progress p JOIN enrollments e
                       ON e.id = p.enrollment_id WHERE e.section_id = s.id
                       AND p.last_viewed_at > now() - interval '14 days') AS activity_14d
            FROM sections s JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            ORDER BY activity_14d DESC, c.code LIMIT 10
            """
        )
    )
    return {
        "totals": dict(totals._mapping),
        "weekly": [dict(r._mapping) for r in weekly],
        "top_offerings": [dict(r._mapping) for r in offerings],
    }
