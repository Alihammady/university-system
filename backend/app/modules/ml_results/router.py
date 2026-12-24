"""Risk alerts (Registrar queue, ADR-019) and course recommendations (docs/ml-design.md).

Scores come from the ML service (Phase 11); the seeded rows are labelled synthetic. Students
never see risk data (Q-07); row-level security enforces it as well.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.modules.audit.service import record

router = APIRouter(tags=["ml_results"])


@router.get("/risk-alerts")
async def risk_alerts(
    session: Session,
    status: Literal["open", "acknowledged", "closed", "all"] = "open",
    actor: Actor = require("risk_alert:read"),
):
    rows = await session.execute(
        text(
            """
            SELECT a.id, a.status, a.action_note, a.created_at, a.closed_at,
                   u.id AS student_user_id, u.full_name_en, u.full_name_ar, p.student_number,
                   r.risk_score, r.risk_level, r.top_factors, r.computed_at,
                   c.code AS course_code, m.version AS model_version, m.data_source
            FROM risk_alerts a
            JOIN risk_predictions r ON r.id = a.risk_prediction_id
            JOIN ml_models m ON m.id = r.model_id
            JOIN users u ON u.id = a.student_user_id
            LEFT JOIN student_profiles p ON p.user_id = u.id
            LEFT JOIN sections s ON s.id = r.section_id
            LEFT JOIN courses c ON c.id = s.course_id
            WHERE (:status = 'all' OR a.status = :status)
            ORDER BY r.risk_score DESC LIMIT 200
            """
        ),
        {"status": status},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class AlertUpdate(BaseModel):
    status: Literal["acknowledged", "closed"]
    action_note: str = Field(min_length=3, max_length=2000)


@router.patch("/risk-alerts/{alert_id}")
async def update_alert(
    alert_id: UUID,
    body: AlertUpdate,
    request: Request,
    session: Session,
    actor: Actor = require("risk_alert:update"),
):
    before = await session.scalar(
        text("SELECT status FROM risk_alerts WHERE id = :id FOR UPDATE"), {"id": alert_id}
    )
    if before is None:
        raise ApiError(404, "not_found")
    if before == "closed":
        raise ApiError(409, "invalid_state")
    await session.execute(
        text(
            "UPDATE risk_alerts SET status = :s, action_note = :n, assigned_to = :u, "
            "closed_at = CASE WHEN :s = 'closed' THEN now() END WHERE id = :id"
        ),
        {"s": body.status, "n": body.action_note, "u": actor.user_id, "id": alert_id},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="risk_alert.update",
        target_type="risk_alert",
        target_id=alert_id,
        before={"status": before},
        after=body.model_dump(),
        request_id=request_id(request),
    )
    return {"id": alert_id, "status": body.status}


@router.get("/me/recommendations")
async def my_recommendations(session: Session, actor: Actor = require("recommendation:read_own")):
    rows = await session.execute(
        text(
            "SELECT r.id, r.score, r.reasons, c.code AS course_code, c.title_en, c.title_ar, "
            "c.credits, t.code AS semester_code, m.data_source FROM course_recommendations r "
            "JOIN courses c ON c.id = r.course_id JOIN semesters t ON t.id = r.semester_id "
            "JOIN ml_models m ON m.id = r.model_id WHERE r.student_user_id = :u "
            "ORDER BY r.score DESC LIMIT 10"
        ),
        {"u": actor.user_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/students")
async def search_students(
    session: Session, q: str = "", actor: Actor = require("student_record:read", "user:read")
):
    rows = await session.execute(
        text(
            "SELECT u.id, u.full_name_en, u.full_name_ar, u.email, p.student_number, p.standing, "
            "pr.code AS program_code FROM student_profiles p JOIN users u ON u.id = p.user_id "
            "LEFT JOIN programs pr ON pr.id = p.program_id WHERE u.deleted_at IS NULL AND "
            "(:q = '' OR u.full_name_en ILIKE '%' || :q || '%' OR u.full_name_ar ILIKE "
            "'%' || :q || '%' OR p.student_number ILIKE '%' || :q || '%' "
            "OR u.email ILIKE '%' || :q || '%') ORDER BY u.full_name_en LIMIT 50"
        ),
        {"q": q.strip()},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/students/{student_id}")
async def student_record(
    student_id: UUID, session: Session, actor: Actor = require("student_record:read")
):
    """Student performance review for the Registrar and Department Heads (in scope)."""
    from app.modules.grading.service import gpa, transcript
    from app.modules.registration.service import active_holds

    profile = (
        await session.execute(
            text(
                "SELECT u.id, u.full_name_en, u.full_name_ar, u.email, p.student_number, "
                "p.standing, pr.code AS program_code, pr.name_en AS program_name_en, "
                "pr.name_ar AS program_name_ar, pr.department_id FROM student_profiles p "
                "JOIN users u ON u.id = p.user_id LEFT JOIN programs pr ON pr.id = p.program_id "
                "WHERE p.user_id = :id"
            ),
            {"id": student_id},
        )
    ).one_or_none()
    if profile is None:
        raise ApiError(404, "not_found")
    data = dict(profile._mapping)
    if not actor.has_role("registrar"):
        scope = actor.department_scope("dept_head")
        if scope is not None and data["department_id"] not in scope:
            raise ApiError(403, "forbidden")
    rows = await transcript(session, student_id)
    current = await session.execute(
        text(
            "SELECT c.code AS course_code, c.title_en, c.title_ar, s.section_code, "
            "(SELECT count(*) FILTER (WHERE r.status = 'absent') * 100.0 / NULLIF(count(*), 0) "
            " FROM attendance_records r WHERE r.enrollment_id = e.id) AS absence_pct "
            "FROM enrollments e JOIN sections s ON s.id = e.section_id "
            "JOIN semesters t ON t.id = s.semester_id AND t.status = 'active' "
            "JOIN courses c ON c.id = s.course_id WHERE e.student_user_id = :u "
            "AND e.status = 'enrolled' ORDER BY c.code"
        ),
        {"u": student_id},
    )
    risk = []
    if actor.has("risk:read"):
        risk_rows = await session.execute(
            text(
                "SELECT r.risk_score, r.risk_level, r.top_factors, r.computed_at, "
                "c.code AS course_code FROM risk_predictions r LEFT JOIN sections s "
                "ON s.id = r.section_id LEFT JOIN courses c ON c.id = s.course_id "
                "WHERE r.student_user_id = :u ORDER BY r.computed_at DESC LIMIT 10"
            ),
            {"u": student_id},
        )
        risk = [dict(r._mapping) for r in risk_rows]
    return {
        "profile": data,
        "cumulative_gpa": gpa(rows),
        "transcript": rows,
        "current": [dict(r._mapping) for r in current],
        "holds": await active_holds(session, student_id),
        "risk": risk,
    }


@router.get("/audit-log")
async def audit_log(
    session: Session,
    action: str | None = None,
    limit: int = 100,
    actor: Actor = require("audit:read"),
):
    rows = await session.execute(
        text(
            "SELECT a.id, a.occurred_at, a.actor_kind, a.action, a.target_type, a.target_id, "
            "a.after, a.request_id, u.email AS actor_email FROM audit_log a "
            "LEFT JOIN users u ON u.id = a.actor_user_id "
            "WHERE (CAST(:action AS text) IS NULL OR a.action LIKE :action || '%') "
            "ORDER BY a.occurred_at DESC LIMIT :limit"
        ),
        {"action": action or None, "limit": min(max(limit, 1), 500)},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/admin/summary")
async def summary(session: Session, actor: Actor = require("analytics:read")):
    """Headline counts for staff dashboards (aggregates only)."""
    row = (
        await session.execute(
            text(
                """
                SELECT
                  (SELECT count(*) FROM student_profiles) AS students,
                  (SELECT count(*) FROM instructor_profiles) AS instructors,
                  (SELECT count(*) FROM courses) AS courses,
                  (SELECT count(*) FROM sections s JOIN semesters t ON t.id = s.semester_id
                     WHERE t.status = 'active') AS active_sections,
                  (SELECT count(*) FROM approvals WHERE status = 'pending') AS pending_approvals,
                  (SELECT count(*) FROM academic_requests
                     WHERE status IN ('submitted', 'in_review')) AS open_requests,
                  (SELECT count(*) FROM risk_alerts WHERE status = 'open') AS open_risk_alerts,
                  (SELECT count(DISTINCT s.id) FROM final_grades g
                     JOIN enrollments e ON e.id = g.enrollment_id
                     JOIN sections s ON s.id = e.section_id
                     WHERE g.status = 'submitted') AS sections_awaiting_publication,
                  (SELECT code FROM semesters WHERE status = 'active' LIMIT 1) AS active_semester
                """
            )
        )
    ).one()
    data = dict(row._mapping)
    if not actor.has("risk_alert:read"):
        data["open_risk_alerts"] = None  # risk rows are hidden from this role by RLS (Q-07)
    return data
