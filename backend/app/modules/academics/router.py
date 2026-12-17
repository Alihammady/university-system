"""Catalog: departments, programs, courses, semesters (docs/module-interfaces.md §3.2)."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, CurrentActor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import COURSE_CHANGED, SEMESTER_ACTIVATED
from app.core.outbox import add_event
from app.modules.audit.service import record

router = APIRouter(tags=["academics"])


@router.get("/departments")
async def departments(session: Session, actor: CurrentActor):
    rows = await session.execute(
        text(
            "SELECT d.id, d.code, d.name_en, d.name_ar, "
            "(SELECT count(*) FROM courses c WHERE c.department_id = d.id) AS course_count "
            "FROM departments d WHERE d.deleted_at IS NULL ORDER BY d.code"
        )
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/programs")
async def programs(session: Session, actor: CurrentActor):
    rows = await session.execute(
        text(
            "SELECT p.id, p.code, p.name_en, p.name_ar, p.degree_level, p.total_credits, "
            "p.department_id FROM programs p ORDER BY p.code"
        )
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/semesters")
async def semesters(session: Session, actor: CurrentActor):
    rows = await session.execute(
        text(
            "SELECT s.id, s.code, s.term, s.name_en, s.name_ar, s.starts_on, s.ends_on, s.status, "
            "w.opens_at AS registration_opens_at, w.closes_at AS registration_closes_at, "
            "(w.id IS NOT NULL AND now() BETWEEN w.opens_at AND w.closes_at) AS registration_open "
            "FROM semesters s LEFT JOIN LATERAL (SELECT * FROM registration_windows rw "
            "WHERE rw.semester_id = s.id ORDER BY rw.opens_at DESC LIMIT 1) w ON true "
            "ORDER BY s.starts_on"
        )
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/courses")
async def courses(
    session: Session, actor: CurrentActor, q: str | None = None, department_id: UUID | None = None
):
    rows = await session.execute(
        text(
            "SELECT c.id, c.code, c.title_en, c.title_ar, c.credits, c.department_id, "
            "d.code AS department_code, "
            "(SELECT string_agg(p.code, ', ' ORDER BY p.code) FROM course_prerequisites cp "
            " JOIN courses p ON p.id = cp.prerequisite_course_id WHERE cp.course_id = c.id) "
            "AS prerequisites FROM courses c JOIN departments d ON d.id = c.department_id "
            "WHERE c.deleted_at IS NULL "
            "AND (CAST(:dept AS uuid) IS NULL OR c.department_id = :dept) "
            "AND (CAST(:q AS text) IS NULL OR c.code ILIKE '%' || :q || '%' "
            "     OR c.title_en ILIKE '%' || :q || '%' OR c.title_ar ILIKE '%' || :q || '%') "
            "ORDER BY c.code LIMIT 300"
        ),
        {"dept": department_id, "q": q or None},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class CourseBody(BaseModel):
    department_id: UUID
    code: str = Field(pattern=r"^[A-Z]{2,6}[0-9]{3}[A-Z]?$")
    title_en: str = Field(min_length=1, max_length=200)
    title_ar: str | None = Field(None, max_length=200)
    credits: int = Field(ge=0, le=12)
    prerequisite_course_ids: list[UUID] = Field(default_factory=list, max_length=10)


@router.post("/courses", status_code=201)
async def create_course(
    body: CourseBody, request: Request, session: Session, actor: Actor = require("catalog:write")
):
    if await session.scalar(text("SELECT 1 FROM courses WHERE code = :c"), {"c": body.code}):
        raise ApiError(409, "conflict", "A course with this code already exists.")
    course_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO courses (id, department_id, code, title_en, title_ar, credits, "
            "created_by) VALUES (:id, :dept, :code, :en, :ar, :credits, :by)"
        ),
        {
            "id": course_id,
            "dept": body.department_id,
            "code": body.code,
            "en": body.title_en,
            "ar": body.title_ar,
            "credits": body.credits,
            "by": actor.user_id,
        },
    )
    for prerequisite in body.prerequisite_course_ids:
        await session.execute(
            text(
                "INSERT INTO course_prerequisites (id, course_id, prerequisite_course_id) "
                "VALUES (:id, :course, :pre)"
            ),
            {"id": uuid7(), "course": course_id, "pre": prerequisite},
        )
    add_event(
        session, COURSE_CHANGED, ("course", course_id), {"code": body.code}, actor_id=actor.user_id
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="course.create",
        target_type="course",
        target_id=course_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return {"id": course_id, "code": body.code}


class SemesterStatusBody(BaseModel):
    status: Literal["planned", "active", "closed"]


@router.patch("/semesters/{semester_id}")
async def set_semester_status(
    semester_id: UUID,
    body: SemesterStatusBody,
    request: Request,
    session: Session,
    actor: Actor = require("catalog:write"),
):
    before = await session.scalar(
        text("SELECT status FROM semesters WHERE id = :id"), {"id": semester_id}
    )
    if before is None:
        raise ApiError(404, "not_found")
    if body.status == "active":
        await session.execute(
            text("UPDATE semesters SET status = 'closed' WHERE status = 'active' AND id <> :id"),
            {"id": semester_id},
        )
        add_event(
            session, SEMESTER_ACTIVATED, ("semester", semester_id), {}, actor_id=actor.user_id
        )
    await session.execute(
        text("UPDATE semesters SET status = :status WHERE id = :id"),
        {"status": body.status, "id": semester_id},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="semester.status",
        target_type="semester",
        target_id=semester_id,
        before={"status": before},
        after={"status": body.status},
        request_id=request_id(request),
    )
    return {"id": semester_id, "status": body.status}


class WindowBody(BaseModel):
    opens_at: str
    closes_at: str


@router.get("/calendar")
async def calendar(session: Session, actor: CurrentActor, semester_id: UUID | None = None):
    rows = await session.execute(
        text(
            "SELECT e.id, e.type, e.event_date, s.code AS semester_code FROM "
            "academic_calendar_events e JOIN semesters s ON s.id = e.semester_id "
            "WHERE (CAST(:sem AS uuid) IS NULL AND e.event_date >= :today - 30) "
            "OR e.semester_id = :sem ORDER BY e.event_date LIMIT 40"
        ),
        {"sem": semester_id, "today": date.today()},
    )
    return {"items": [dict(r._mapping) for r in rows]}
