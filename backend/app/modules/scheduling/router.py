"""Sections, instructors, rooms and meeting times (docs/module-interfaces.md §3.3)."""

from __future__ import annotations

from datetime import time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from app.core.api import PageParams, page
from app.core.db.base import uuid7
from app.core.deps import Actor, CurrentActor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import INSTRUCTOR_ASSIGNED, SECTION_CREATED
from app.core.outbox import add_event
from app.modules.audit.service import record

router = APIRouter(tags=["scheduling"])

SECTION_SELECT = """
SELECT s.id, s.section_code, s.capacity, s.enrolled_count, s.waitlist_capacity, s.status,
       s.semester_id, t.code AS semester_code, c.id AS course_id, c.code AS course_code,
       c.title_en, c.title_ar, c.credits, d.code AS department_code, c.department_id,
       (SELECT count(*) FROM waitlist_entries w WHERE w.section_id = s.id AND w.status = 'active')
         AS waitlist_count,
       (SELECT string_agg(u.full_name_en, ', ') FROM section_instructors si
          JOIN users u ON u.id = si.instructor_user_id WHERE si.section_id = s.id)
         AS instructor_names,
       (SELECT json_agg(json_build_object('weekday', m.weekday, 'start_time', m.start_time,
          'end_time', m.end_time, 'room', r.code) ORDER BY m.weekday, m.start_time)
          FROM section_meetings m LEFT JOIN rooms r ON r.id = m.room_id
          WHERE m.section_id = s.id) AS meetings
FROM sections s
JOIN semesters t ON t.id = s.semester_id
JOIN courses c ON c.id = s.course_id
JOIN departments d ON d.id = c.department_id
"""


async def teaches(session, actor: Actor, section_id: UUID) -> bool:
    return bool(
        await session.scalar(
            text(
                "SELECT 1 FROM section_instructors WHERE section_id = :s "
                "AND instructor_user_id = :u"
            ),
            {"s": section_id, "u": actor.user_id},
        )
    )


async def section_or_404(session, section_id: UUID) -> dict:
    row = (
        await session.execute(text(SECTION_SELECT + " WHERE s.id = :id"), {"id": section_id})
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    return dict(row._mapping)


@router.get("/sections")
async def list_sections(
    session: Session,
    actor: CurrentActor,
    semester_id: UUID | None = None,
    department_id: UUID | None = None,
    q: str | None = None,
    params: PageParams = Depends(),
):
    after = params.after or [None, None]
    rows = await session.execute(
        text(
            SECTION_SELECT + " WHERE (CAST(:sem AS uuid) IS NULL OR s.semester_id = :sem) "
            "AND (CAST(:dept AS uuid) IS NULL OR c.department_id = :dept) "
            "AND s.status <> 'cancelled' "
            "AND (CAST(:q AS text) IS NULL OR c.code ILIKE '%' || :q || '%' "
            "     OR c.title_en ILIKE '%' || :q || '%' OR c.title_ar ILIKE '%' || :q || '%') "
            "AND (CAST(:after_code AS text) IS NULL OR (c.code, s.section_code) > "
            "     (CAST(:after_code AS text), CAST(:after_section AS text))) "
            "ORDER BY c.code, s.section_code LIMIT :limit"
        ),
        {
            "sem": semester_id,
            "dept": department_id,
            "q": q or None,
            "after_code": after[0],
            "after_section": after[1],
            "limit": params.limit + 1,
        },
    )
    return page([dict(r._mapping) for r in rows], params, ("course_code", "section_code"))


@router.get("/sections/{section_id}")
async def get_section(section_id: UUID, session: Session, actor: CurrentActor):
    return await section_or_404(session, section_id)


@router.get("/me/teaching")
async def my_sections(
    session: Session,
    semester_id: UUID | None = None,
    actor: Actor = require("section:read_assigned"),
):
    rows = await session.execute(
        text(
            SECTION_SELECT + " JOIN section_instructors si ON si.section_id = s.id "
            "WHERE si.instructor_user_id = :u AND ((CAST(:sem AS uuid) IS NULL "
            "AND t.status = 'active') OR s.semester_id = :sem) ORDER BY c.code, s.section_code"
        ),
        {"u": actor.user_id, "sem": semester_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class MeetingBody(BaseModel):
    weekday: int = Field(ge=1, le=7)
    start_time: time
    end_time: time
    room_id: UUID | None = None

    @model_validator(mode="after")
    def _ordered(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class SectionBody(BaseModel):
    course_id: UUID
    semester_id: UUID
    section_code: str = Field(pattern=r"^[0-9A-Z]{1,4}$")
    capacity: int = Field(ge=1, le=500)
    waitlist_capacity: int = Field(10, ge=0, le=200)
    instructor_user_id: UUID | None = None
    status: Literal["planned", "open"] = "open"
    meetings: list[MeetingBody] = Field(default_factory=list, max_length=7)


@router.post("/sections", status_code=201)
async def create_section(
    body: SectionBody, request: Request, session: Session, actor: Actor = require("catalog:write")
):
    exists = await session.scalar(
        text(
            "SELECT 1 FROM sections WHERE course_id = :c AND semester_id = :s "
            "AND section_code = :code"
        ),
        {"c": body.course_id, "s": body.semester_id, "code": body.section_code},
    )
    if exists:
        raise ApiError(409, "conflict", "This section code already exists for the course.")
    section_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO sections (id, course_id, semester_id, section_code, capacity, "
            "waitlist_capacity, status, created_by) VALUES (:id, :c, :s, :code, :cap, :wl, "
            ":status, :by)"
        ),
        {
            "id": section_id,
            "c": body.course_id,
            "s": body.semester_id,
            "code": body.section_code,
            "cap": body.capacity,
            "wl": body.waitlist_capacity,
            "status": body.status,
            "by": actor.user_id,
        },
    )
    for meeting in body.meetings:
        if meeting.room_id:
            clash = await session.scalar(
                text(
                    "SELECT 1 FROM section_meetings m JOIN sections x ON x.id = m.section_id "
                    "WHERE x.semester_id = :sem AND m.room_id = :room AND m.weekday = :day "
                    "AND m.start_time < :end AND :start < m.end_time"
                ),
                {
                    "sem": body.semester_id,
                    "room": meeting.room_id,
                    "day": meeting.weekday,
                    "start": meeting.start_time,
                    "end": meeting.end_time,
                },
            )
            if clash:
                raise ApiError(409, "schedule_conflict", "The room is already booked then.")
        await session.execute(
            text(
                "INSERT INTO section_meetings (id, section_id, weekday, start_time, end_time, "
                "room_id) VALUES (:id, :s, :d, :st, :et, :r)"
            ),
            {
                "id": uuid7(),
                "s": section_id,
                "d": meeting.weekday,
                "st": meeting.start_time,
                "et": meeting.end_time,
                "r": meeting.room_id,
            },
        )
    if body.instructor_user_id:
        await _assign(session, actor, section_id, body.instructor_user_id)
    add_event(session, SECTION_CREATED, ("section", section_id), {}, actor_id=actor.user_id)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="section.create",
        target_type="section",
        target_id=section_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return await section_or_404(session, section_id)


async def _assign(session, actor: Actor, section_id: UUID, instructor: UUID) -> None:
    is_instructor = await session.scalar(
        text(
            "SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id "
            "WHERE ur.user_id = :u AND r.code = 'instructor'"
        ),
        {"u": instructor},
    )
    if not is_instructor:
        raise ApiError(422, "validation_failed", "The user is not an instructor.")
    await session.execute(
        text(
            "INSERT INTO section_instructors (id, section_id, instructor_user_id, role) "
            "VALUES (:id, :s, :u, 'primary') ON CONFLICT DO NOTHING"
        ),
        {"id": uuid7(), "s": section_id, "u": instructor},
    )
    add_event(
        session,
        INSTRUCTOR_ASSIGNED,
        ("section", section_id),
        {"instructor_user_id": str(instructor)},
        actor_id=actor.user_id,
    )


class AssignBody(BaseModel):
    instructor_user_id: UUID


@router.post("/sections/{section_id}/instructors", status_code=201)
async def assign_instructor(
    section_id: UUID,
    body: AssignBody,
    request: Request,
    session: Session,
    actor: Actor = require("catalog:write"),
):
    await section_or_404(session, section_id)
    await _assign(session, actor, section_id, body.instructor_user_id)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="section.assign_instructor",
        target_type="section",
        target_id=section_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return await section_or_404(session, section_id)


@router.get("/rooms")
async def rooms(session: Session, actor: Actor = require("catalog:write")):
    rows = await session.execute(
        text("SELECT id, code, building, capacity FROM rooms ORDER BY code")
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/instructors")
async def instructors(session: Session, actor: Actor = require("catalog:write")):
    rows = await session.execute(
        text(
            "SELECT u.id, u.full_name_en, u.full_name_ar, u.email, d.code AS department_code "
            "FROM instructor_profiles p JOIN users u ON u.id = p.user_id "
            "LEFT JOIN departments d ON d.id = p.department_id "
            "WHERE u.status = 'active' ORDER BY d.code, u.full_name_en"
        )
    )
    return {"items": [dict(r._mapping) for r in rows]}
