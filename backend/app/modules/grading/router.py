"""Grades: transcript and GPA, gradebook, final grade submission, publication, amendments."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import APPROVAL_REQUESTED, GRADE_PUBLISHED, GRADES_SUBMITTED
from app.core.outbox import add_event
from app.modules.audit.service import record
from app.modules.grading import service
from app.modules.notifications.service import notify, notify_role
from app.modules.scheduling.router import section_or_404, teaches

router = APIRouter(tags=["grading"])


@router.get("/me/grades")
async def my_grades(session: Session, actor: Actor = require("grade:read_own")):
    rows = await service.transcript(session, actor.user_id)
    semesters: dict[str, dict] = {}
    for row in rows:
        semester = semesters.setdefault(
            row["semester_code"],
            {
                "semester_code": row["semester_code"],
                "name_en": row["semester_name_en"],
                "name_ar": row["semester_name_ar"],
                "courses": [],
            },
        )
        semester["courses"].append(row)
    for semester in semesters.values():
        semester["gpa"] = service.gpa(semester["courses"])
        semester["credits"] = sum(
            c["credits"] for c in semester["courses"] if c["grade_points"] is not None
        )
    graded = [r for r in rows if r["grade_points"] is not None and r["counts_in_gpa"]]
    released = await session.execute(
        text(
            """
            SELECT c.code AS course_code, gi.name, gi.weight, sc.score
            FROM enrollments e JOIN sections s ON s.id = e.section_id
            JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            JOIN grade_items gi ON gi.section_id = s.id
            JOIN scores sc ON sc.grade_item_id = gi.id AND sc.enrollment_id = e.id
                 AND sc.status = 'released'
            WHERE e.student_user_id = :u AND e.status = 'enrolled' ORDER BY c.code, gi.name
            """
        ),
        {"u": actor.user_id},
    )
    return {
        "cumulative_gpa": service.gpa(rows),
        "earned_credits": sum(
            r["credits"]
            for r in {r["course_code"]: r for r in graded}.values()
            if r["letter"] not in ("F",)
        ),
        "semesters": list(semesters.values()),
        "current_scores": [dict(r._mapping) for r in released],
    }


async def _assigned_section(session, actor: Actor, section_id: UUID) -> dict:
    section = await section_or_404(session, section_id)
    if not await teaches(session, actor, section_id):
        raise ApiError(403, "forbidden")
    return section


@router.get("/sections/{section_id}/gradebook")
async def gradebook(
    section_id: UUID, session: Session, actor: Actor = require("grade:read_assigned")
):
    section = await _assigned_section(session, actor, section_id)
    items = await session.execute(
        text(
            "SELECT id, name, weight, assessment_id FROM grade_items WHERE section_id = :s "
            "ORDER BY created_at, name"
        ),
        {"s": section_id},
    )
    students = await session.execute(
        text(
            """
            SELECT e.id AS enrollment_id, u.full_name_en, u.full_name_ar, p.student_number,
                   g.id AS final_grade_id, g.status AS final_status, g.letter,
                   g.numeric_score, g.version,
                   COALESCE((SELECT json_object_agg(sc.grade_item_id, json_build_object(
                     'score', sc.score, 'status', sc.status)) FROM scores sc
                     WHERE sc.enrollment_id = e.id), '{}') AS scores
            FROM enrollments e JOIN users u ON u.id = e.student_user_id
            LEFT JOIN student_profiles p ON p.user_id = u.id
            LEFT JOIN final_grades g ON g.enrollment_id = e.id AND g.status <> 'superseded'
            WHERE e.section_id = :s AND e.status IN ('enrolled', 'completed')
            ORDER BY u.full_name_en
            """
        ),
        {"s": section_id},
    )
    student_rows = [dict(r._mapping) for r in students]
    statuses = {row["final_status"] for row in student_rows}
    return {
        "section": section,
        "items": [dict(r._mapping) for r in items],
        "students": student_rows,
        "locked": bool(statuses & {"published", "approved"})
        or (bool(student_rows) and statuses == {"submitted"}),
    }


class ItemBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    weight: Decimal = Field(gt=0, le=100)
    assessment_id: UUID | None = None


@router.post("/sections/{section_id}/grade-items", status_code=201)
async def add_item(
    section_id: UUID, body: ItemBody, session: Session, actor: Actor = require("grade:write_draft")
):
    await _assigned_section(session, actor, section_id)
    total = await session.scalar(
        text("SELECT COALESCE(sum(weight), 0) FROM grade_items WHERE section_id = :s"),
        {"s": section_id},
    )
    if total + body.weight > 100:
        raise ApiError(422, "validation_failed", "Grade item weights cannot exceed 100 in total.")
    item_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO grade_items (id, section_id, name, weight, assessment_id, created_by) "
            "VALUES (:id, :s, :name, :weight, :a, :by)"
        ),
        {
            "id": item_id,
            "s": section_id,
            "name": body.name,
            "weight": body.weight,
            "a": body.assessment_id,
            "by": actor.user_id,
        },
    )
    return {"id": item_id}


class ScoreEntry(BaseModel):
    enrollment_id: UUID
    grade_item_id: UUID
    score: Decimal = Field(ge=0)


class ScoresBody(BaseModel):
    scores: list[ScoreEntry] = Field(min_length=1, max_length=2000)
    release: bool = False


@router.put("/sections/{section_id}/scores")
async def save_scores(
    section_id: UUID,
    body: ScoresBody,
    request: Request,
    session: Session,
    actor: Actor = require("grade:write_draft"),
):
    """Save draft scores (points out of each item's weight); ``release`` shows them to students."""
    book = await gradebook(section_id, session, actor)
    if book["locked"]:
        raise ApiError(409, "grade_locked")
    weights = {item["id"]: item["weight"] for item in book["items"]}
    enrollments = {row["enrollment_id"] for row in book["students"]}
    for entry in body.scores:
        if entry.grade_item_id not in weights or entry.enrollment_id not in enrollments:
            raise ApiError(422, "validation_failed", "Unknown grade item or student.")
        if entry.score > weights[entry.grade_item_id]:
            raise ApiError(
                422,
                "validation_failed",
                f"A score cannot exceed the item weight ({weights[entry.grade_item_id]}).",
            )
        await session.execute(
            text(
                "INSERT INTO scores (id, grade_item_id, enrollment_id, score, status, released_at, "
                "created_by) VALUES (:id, :item, :e, :score, :status, "
                "CASE WHEN :release THEN now() END, :by) "
                "ON CONFLICT (grade_item_id, enrollment_id) DO UPDATE SET score = EXCLUDED.score, "
                "status = CASE WHEN :release THEN 'released' ELSE scores.status END, "
                "released_at = CASE WHEN :release THEN now() ELSE scores.released_at END, "
                "updated_by = EXCLUDED.created_by"
            ),
            {
                "id": uuid7(),
                "item": entry.grade_item_id,
                "e": entry.enrollment_id,
                "score": entry.score,
                "status": "released" if body.release else "draft",
                "release": body.release,
                "by": actor.user_id,
            },
        )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="scores.save",
        target_type="section",
        target_id=section_id,
        after={"count": len(body.scores), "release": body.release},
        request_id=request_id(request),
    )
    return {"saved": len(body.scores)}


@router.post("/sections/{section_id}/final-grades/submit")
async def submit_final_grades(
    section_id: UUID,
    request: Request,
    session: Session,
    actor: Actor = require("grade:submit_final"),
):
    section = await _assigned_section(session, actor, section_id)
    published = await session.scalar(
        text(
            "SELECT count(*) FROM final_grades g JOIN enrollments e ON e.id = g.enrollment_id "
            "WHERE e.section_id = :s AND g.status IN ('published', 'approved')"
        ),
        {"s": section_id},
    )
    if published:
        raise ApiError(409, "grade_locked")
    count = await service.submit_section(session, section_id)
    add_event(
        session, GRADES_SUBMITTED, ("section", section_id), {"count": count}, actor_id=actor.user_id
    )
    await notify_role(
        session,
        "registrar",
        "grades.submitted",
        {"section_id": str(section_id), "course_code": section["course_code"]},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="grades.submit",
        target_type="section",
        target_id=section_id,
        after={"count": count},
        request_id=request_id(request),
    )
    return {"submitted": count}


# --- Registrar: publication ------------------------------------------------------------------


@router.get("/final-grades/submitted")
async def submitted_sections(session: Session, actor: Actor = require("grade:publish")):
    rows = await session.execute(
        text(
            """
            SELECT s.id AS section_id, c.code AS course_code, c.title_en, c.title_ar,
                   s.section_code, t.code AS semester_code, count(g.id) AS grades,
                   round(avg(g.numeric_score), 2) AS average,
                   (SELECT string_agg(u.full_name_en, ', ') FROM section_instructors si
                      JOIN users u ON u.id = si.instructor_user_id WHERE si.section_id = s.id)
                      AS instructor_names
            FROM final_grades g JOIN enrollments e ON e.id = g.enrollment_id
            JOIN sections s ON s.id = e.section_id JOIN courses c ON c.id = s.course_id
            JOIN semesters t ON t.id = s.semester_id
            WHERE g.status = 'submitted'
            GROUP BY s.id, c.code, c.title_en, c.title_ar, s.section_code, t.code
            ORDER BY c.code, s.section_code
            """
        )
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.post("/sections/{section_id}/final-grades/publish")
async def publish(
    section_id: UUID, request: Request, session: Session, actor: Actor = require("grade:publish")
):
    section = await section_or_404(session, section_id)
    rows = await session.execute(
        text(
            "UPDATE final_grades g SET status = 'published', published_at = now(), "
            "published_by = :by FROM enrollments e WHERE e.id = g.enrollment_id "
            "AND e.section_id = :s AND g.status = 'submitted' RETURNING g.id, e.student_user_id"
        ),
        {"s": section_id, "by": actor.user_id},
    )
    published = rows.all()
    if not published:
        raise ApiError(409, "invalid_state", "No submitted grades to publish.")
    for grade_id, student in published:
        add_event(
            session,
            GRADE_PUBLISHED,
            ("final_grade", grade_id),
            {"section_id": str(section_id)},
            actor_id=actor.user_id,
        )
        await notify(session, student, "grade.published", {"course_code": section["course_code"]})
    await record(
        session,
        actor_user_id=actor.user_id,
        action="grades.publish",
        target_type="section",
        target_id=section_id,
        after={"count": len(published)},
        request_id=request_id(request),
    )
    return {"published": len(published)}


# --- Amendments ------------------------------------------------------------------------------


class AmendBody(BaseModel):
    proposed_score: Decimal = Field(ge=0, le=100)
    reason: str = Field(min_length=5, max_length=2000)


@router.post("/final-grades/{grade_id}/change-requests", status_code=201)
async def request_amendment(
    grade_id: UUID,
    body: AmendBody,
    request: Request,
    session: Session,
    actor: Actor = require("grade:write_draft"),
):
    grade = (
        await session.execute(
            text(
                "SELECT g.id, g.status, e.section_id FROM final_grades g "
                "JOIN enrollments e ON e.id = g.enrollment_id WHERE g.id = :id"
            ),
            {"id": grade_id},
        )
    ).one_or_none()
    if grade is None:
        raise ApiError(404, "not_found")
    if not await teaches(session, actor, grade.section_id):
        raise ApiError(403, "forbidden")
    if grade.status != "published":
        raise ApiError(409, "invalid_state", "Only published grades are amended.")
    pending = await session.scalar(
        text(
            "SELECT 1 FROM grade_change_requests WHERE final_grade_id = :g AND status = 'pending'"
        ),
        {"g": grade_id},
    )
    if pending:
        raise ApiError(409, "conflict", "An amendment for this grade is already pending.")
    letter, _ = service.letter_for(body.proposed_score, await service.scale(session))
    change_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO grade_change_requests (id, final_grade_id, requested_by, proposed_score, "
            "proposed_letter, reason) VALUES (:id, :g, :by, :score, :letter, :reason)"
        ),
        {
            "id": change_id,
            "g": grade_id,
            "by": actor.user_id,
            "score": body.proposed_score,
            "letter": letter,
            "reason": body.reason,
        },
    )
    approval_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO approvals (id, operation, target_type, target_id, payload, requested_by) "
            "VALUES (:id, 'grade.amend', 'grade_change_request', :t, CAST(:p AS jsonb), :by)"
        ),
        {
            "id": approval_id,
            "t": change_id,
            "by": actor.user_id,
            "p": f'{{"proposed_letter": "{letter}", "proposed_score": "{body.proposed_score}"}}',
        },
    )
    add_event(
        session,
        APPROVAL_REQUESTED,
        ("approval", approval_id),
        {"operation": "grade.amend"},
        actor_id=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="grade.amend_request",
        target_type="final_grade",
        target_id=grade_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return {"change_request_id": change_id, "approval_id": approval_id, "proposed_letter": letter}
