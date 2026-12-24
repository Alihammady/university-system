"""Student registration and schedule endpoints (FR student registration, ADR-020)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.api import Idempotency
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.modules.audit.service import record
from app.modules.registration import service
from app.modules.scheduling.router import SECTION_SELECT

router = APIRouter(tags=["registration"])


async def registration_semester(session, semester_id: UUID | None):
    """The requested semester, else the one whose registration window is open, else planned."""
    row = (
        await session.execute(
            text(
                "SELECT s.id, s.code, s.name_en, s.name_ar, s.status, w.opens_at, w.closes_at, "
                "(w.id IS NOT NULL AND now() BETWEEN w.opens_at AND w.closes_at) AS open "
                "FROM semesters s LEFT JOIN registration_windows w ON w.semester_id = s.id "
                "WHERE (CAST(:sem AS uuid) IS NULL OR s.id = :sem) "
                "ORDER BY (CAST(:sem AS uuid) IS NOT NULL) DESC, "
                "(w.id IS NOT NULL AND now() BETWEEN w.opens_at AND w.closes_at) DESC, "
                "(s.status = 'planned') DESC, s.starts_on DESC LIMIT 1"
            ),
            {"sem": semester_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    return dict(row._mapping)


@router.get("/me/registration")
async def my_registration(
    session: Session,
    semester_id: UUID | None = None,
    actor: Actor = require("enrollment:read_own"),
):
    semester = await registration_semester(session, semester_id)
    enrolled = await session.execute(
        text(
            SECTION_SELECT + " JOIN enrollments e ON e.section_id = s.id "
            "WHERE e.student_user_id = :u AND s.semester_id = :sem AND e.status = 'enrolled' "
            "ORDER BY c.code"
        ),
        {"u": actor.user_id, "sem": semester["id"]},
    )
    enrolled_rows = [dict(r._mapping) for r in enrolled]
    enrollment_ids = await session.execute(
        text(
            "SELECT e.section_id, e.id FROM enrollments e JOIN sections s ON s.id = e.section_id "
            "WHERE e.student_user_id = :u AND s.semester_id = :sem AND e.status = 'enrolled'"
        ),
        {"u": actor.user_id, "sem": semester["id"]},
    )
    ids = dict(enrollment_ids.tuples().all())
    for row in enrolled_rows:
        row["enrollment_id"] = ids.get(row["id"])
    waitlisted = await session.execute(
        text(
            SECTION_SELECT + " JOIN waitlist_entries w ON w.section_id = s.id "
            "WHERE w.student_user_id = :u AND w.status = 'active' AND s.semester_id = :sem "
            "ORDER BY c.code"
        ),
        {"u": actor.user_id, "sem": semester["id"]},
    )
    waitlisted_rows = [dict(r._mapping) for r in waitlisted]
    positions = await session.execute(
        text(
            "SELECT section_id, position FROM waitlist_entries WHERE student_user_id = :u "
            "AND status = 'active'"
        ),
        {"u": actor.user_id},
    )
    position_by_section = dict(positions.tuples().all())
    for row in waitlisted_rows:
        row["position"] = position_by_section.get(row["id"])
    maximum = int(await service.setting(session, "registration.max_credits_per_term", 18))
    minimum = int(await service.setting(session, "registration.min_credits_per_term", 12))
    return {
        "semester": semester,
        "enrolled": enrolled_rows,
        "waitlisted": waitlisted_rows,
        "credits": sum(row["credits"] for row in enrolled_rows),
        "min_credits": minimum,
        "max_credits": maximum,
        "holds": await service.active_holds(session, actor.user_id),
    }


class EnrollBody(BaseModel):
    section_id: UUID
    join_waitlist: bool = False


@router.post("/enrollments", status_code=201)
async def enroll(
    body: EnrollBody,
    request: Request,
    response: Response,
    session: Session,
    actor: Actor = require("enrollment:write_own"),
):
    """Register for a section. Requires ``Idempotency-Key`` (ADR-020)."""
    idempotency = Idempotency(session, actor.user_id, request, body.model_dump(mode="json"))
    stored = await idempotency.replay()
    if stored is not None:
        response.status_code = stored[0]
        return stored[1]
    result = await service.enroll(
        session,
        actor.user_id,
        body.section_id,
        join_waitlist=body.join_waitlist,
        actor=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action=f"enrollment.{result['result']}",
        target_type="section",
        target_id=body.section_id,
        after=result,
        request_id=request_id(request),
    )
    return await idempotency.store(201, result)


@router.delete("/enrollments/{enrollment_id}")
async def drop(
    enrollment_id: UUID,
    request: Request,
    session: Session,
    actor: Actor = require("enrollment:write_own"),
):
    result = await service.drop(session, enrollment_id, actor.user_id, actor.user_id)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="enrollment.drop",
        target_type="enrollment",
        target_id=enrollment_id,
        after=result,
        request_id=request_id(request),
    )
    return result


@router.delete("/sections/{section_id}/waitlist", status_code=204)
async def leave_waitlist(
    section_id: UUID,
    response: Response,
    session: Session,
    actor: Actor = require("enrollment:write_own"),
):
    await service.leave_waitlist(session, section_id, actor.user_id)
    response.status_code = 204
    return response


@router.get("/me/schedule")
async def my_schedule(
    session: Session,
    semester_id: UUID | None = None,
    actor: Actor = require("schedule:read_own"),
):
    rows = await session.execute(
        text(
            SECTION_SELECT + " JOIN enrollments e ON e.section_id = s.id "
            "WHERE e.student_user_id = :u AND e.status = 'enrolled' AND "
            "((CAST(:sem AS uuid) IS NULL AND t.status = 'active') OR s.semester_id = :sem) "
            "ORDER BY c.code"
        ),
        {"u": actor.user_id, "sem": semester_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/me/eligibility/{section_id}")
async def eligibility(
    section_id: UUID, session: Session, actor: Actor = require("enrollment:read_own")
):
    """Dry run of the registration rules, so the UI can explain why a section is blocked."""
    section = (
        await session.execute(
            text(
                "SELECT s.id, s.course_id, s.semester_id, s.capacity, s.enrolled_count, "
                "s.waitlist_capacity, s.status, c.credits, c.code FROM sections s "
                "JOIN courses c ON c.id = s.course_id WHERE s.id = :id"
            ),
            {"id": section_id},
        )
    ).one_or_none()
    if section is None:
        raise ApiError(404, "not_found")
    try:
        await service.check_rules(session, actor.user_id, section)
    except ApiError as error:
        return {"eligible": False, "code": error.code, "detail": error.detail}
    return {"eligible": True, "full": section.enrolled_count >= section.capacity}


# --- Holds (Registrar) ------------------------------------------------------------------------


class HoldBody(BaseModel):
    student_user_id: UUID
    type: str
    reason: str


@router.get("/students/{student_id}/holds")
async def student_holds(
    student_id: UUID, session: Session, actor: Actor = require("student_record:read")
):
    return {"items": await service.active_holds(session, student_id)}
