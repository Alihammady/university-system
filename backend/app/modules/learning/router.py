"""Learning content and progress (ADR-025).

Instructors build modules of ordered items (pages, links, videos, course materials and
assessments) in the offerings they teach. Students see published modules once they unlock and
record their progress; an assessment item counts as done once it is submitted. Course progress
is the share of required items done in the modules a student can open.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, HttpUrl, model_validator
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.modules.audit.service import record
from app.modules.notifications.service import notify
from app.modules.scheduling.router import teaches

router = APIRouter(tags=["learning"])

# Required items a student can open, and whether each is done. Shared by "my courses", the
# module view and analytics. :section and :enrollment are bound by the caller.
ITEM_STATE = """
SELECT e.id AS enrollment_id, i.id, i.module_id, i.kind, i.required,
       (p.completed_at IS NOT NULL OR (i.kind = 'assessment' AND EXISTS (
            SELECT 1 FROM submissions x WHERE x.assessment_id = i.assessment_id
            AND x.enrollment_id = e.id AND x.status <> 'in_progress'))) AS done
FROM enrollments e
JOIN course_modules m ON m.section_id = e.section_id AND m.status = 'published'
     AND m.deleted_at IS NULL AND (m.unlock_at IS NULL OR m.unlock_at <= now())
JOIN module_items i ON i.module_id = m.id AND i.deleted_at IS NULL
LEFT JOIN item_progress p ON p.item_id = i.id AND p.enrollment_id = e.id
"""

PROGRESS_SQL = f"""
SELECT e.id AS enrollment_id,
       count(*) FILTER (WHERE st.required) AS required_items,
       count(*) FILTER (WHERE st.required AND st.done) AS completed_items
FROM enrollments e LEFT JOIN ({ITEM_STATE} WHERE e.id = :enrollment) st ON true
WHERE e.id = :enrollment GROUP BY e.id
"""


def percent(done: int, total: int) -> int:
    return round(100 * done / total) if total else 0


async def enrollment_for(session, actor: Actor, section_id: UUID) -> UUID | None:
    return await session.scalar(
        text(
            "SELECT id FROM enrollments WHERE student_user_id = :u AND section_id = :s "
            "AND status IN ('enrolled', 'completed')"
        ),
        {"u": actor.user_id, "s": section_id},
    )


async def participant(session, actor: Actor, section_id: UUID) -> tuple[bool, UUID | None]:
    """(teaches, enrollment) for a course participant; 403 for anyone else."""
    if await teaches(session, actor, section_id):
        return True, None
    enrollment = await enrollment_for(session, actor, section_id)
    if enrollment is None:
        raise ApiError(403, "forbidden")
    return False, enrollment


async def _assigned(session, actor: Actor, section_id: UUID) -> None:
    if not await teaches(session, actor, section_id):
        raise ApiError(403, "forbidden")


# --- Reading ----------------------------------------------------------------------------------


@router.get("/me/courses")
async def my_courses(session: Session, actor: Actor = require("self:read")):
    """Course offerings of the active semester: a student's enrollments with progress, or the
    offerings an instructor teaches."""
    rows = await session.execute(
        text(
            """
            SELECT s.id AS section_id, s.section_code, c.code AS course_code,
                   c.title_en AS course_title_en, c.title_ar AS course_title_ar, c.credits,
                   t.code AS semester_code, e.id AS enrollment_id,
                   (e.id IS NULL) AS teaching,
                   (SELECT string_agg(u.full_name_en, ', ') FROM section_instructors si
                    JOIN users u ON u.id = si.instructor_user_id WHERE si.section_id = s.id)
                    AS instructor_names,
                   (SELECT count(*) FROM course_modules m WHERE m.section_id = s.id
                    AND m.status = 'published' AND m.deleted_at IS NULL) AS module_count,
                   (SELECT min(a.due_at) FROM assessments a WHERE a.section_id = s.id
                    AND a.status = 'published' AND a.due_at > now()) AS next_due_at
            FROM sections s
            JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            LEFT JOIN enrollments e ON e.section_id = s.id AND e.student_user_id = :u
                 AND e.status IN ('enrolled', 'completed')
            WHERE e.id IS NOT NULL OR EXISTS (SELECT 1 FROM section_instructors si
                  WHERE si.section_id = s.id AND si.instructor_user_id = :u)
            ORDER BY c.code, s.section_code
            """
        ),
        {"u": actor.user_id},
    )
    items = []
    for r in rows:
        item = dict(r._mapping)
        if r.enrollment_id:
            p = (await session.execute(text(PROGRESS_SQL), {"enrollment": r.enrollment_id})).one()
            item["required_items"] = p.required_items
            item["completed_items"] = p.completed_items
            item["progress_pct"] = percent(p.completed_items, p.required_items)
        items.append(item)
    return {"items": items}


@router.get("/sections/{section_id}/modules")
async def modules(section_id: UUID, session: Session, actor: Actor = require("self:read")):
    instructor, enrollment = await participant(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT id, title, description, position, status, unlock_at, published_at "
            "FROM course_modules WHERE section_id = :s AND deleted_at IS NULL "
            "AND (:instructor OR status = 'published') ORDER BY position"
        ),
        {"s": section_id, "instructor": instructor},
    )
    modules_ = [dict(r._mapping) for r in rows]
    items = await session.execute(
        text(
            """
            SELECT i.id, i.module_id, i.kind, i.title, i.body, i.url, i.material_id,
                   i.assessment_id, i.required, i.estimated_minutes, i.position,
                   a.type AS assessment_type, a.due_at AS assessment_due_at,
                   a.status AS assessment_status, cm.title AS material_title,
                   cm.kind AS material_kind, cm.url AS material_url, cm.body AS material_body,
                   p.completed_at, p.last_viewed_at,
                   EXISTS (SELECT 1 FROM submissions x WHERE x.assessment_id = i.assessment_id
                           AND x.enrollment_id = :e AND x.status <> 'in_progress') AS submitted
            FROM module_items i
            JOIN course_modules m ON m.id = i.module_id
            LEFT JOIN assessments a ON a.id = i.assessment_id
            LEFT JOIN course_materials cm ON cm.id = i.material_id
            LEFT JOIN item_progress p ON p.item_id = i.id AND p.enrollment_id = :e
            WHERE m.section_id = :s AND i.deleted_at IS NULL AND m.deleted_at IS NULL
            ORDER BY i.position
            """
        ),
        {"s": section_id, "e": enrollment},
    )
    now = datetime.now(UTC)
    by_module: dict[UUID, list[dict]] = {}
    for r in items:
        item = dict(r._mapping)
        if (
            not instructor
            and item["kind"] == "assessment"
            and item["assessment_status"] != "published"
        ):
            continue
        item["done"] = bool(item["completed_at"]) or (
            item["kind"] == "assessment" and item["submitted"]
        )
        by_module.setdefault(r.module_id, []).append(item)
    required = done = 0
    for module in modules_:
        locked = bool(module["unlock_at"] and module["unlock_at"] > now)
        module["locked"] = locked and not instructor
        module["items"] = [] if module["locked"] else by_module.get(module["id"], [])
        if not module["locked"]:
            required += sum(1 for i in module["items"] if i["required"])
            done += sum(1 for i in module["items"] if i["required"] and i["done"])
    result = {"is_instructor": instructor, "modules": modules_}
    if enrollment:
        result["progress"] = {
            "required_items": required,
            "completed_items": done,
            "progress_pct": percent(done, required),
        }
    return result


class ProgressBody(BaseModel):
    completed: bool = True


@router.post("/module-items/{item_id}/progress")
async def record_progress(
    item_id: UUID,
    body: ProgressBody,
    session: Session,
    actor: Actor = require("progress:write_own"),
):
    """Record a view, and completion when ``completed``. Assessments complete by submission."""
    item = (
        await session.execute(
            text(
                "SELECT i.id, i.kind, m.section_id, m.status, m.unlock_at FROM module_items i "
                "JOIN course_modules m ON m.id = i.module_id WHERE i.id = :id "
                "AND i.deleted_at IS NULL AND m.deleted_at IS NULL"
            ),
            {"id": item_id},
        )
    ).one_or_none()
    if item is None or item.status != "published":
        raise ApiError(404, "not_found")
    if item.unlock_at and item.unlock_at > datetime.now(UTC):
        raise ApiError(409, "invalid_state", "This module is not open yet.")
    enrollment = await enrollment_for(session, actor, item.section_id)
    if enrollment is None:
        raise ApiError(403, "forbidden")
    completed = body.completed and item.kind != "assessment"
    await session.execute(
        text(
            "INSERT INTO item_progress (id, item_id, enrollment_id, first_viewed_at, "
            "last_viewed_at, completed_at) VALUES (:id, :item, :e, now(), now(), "
            "CASE WHEN :done THEN now() END) ON CONFLICT (item_id, enrollment_id) DO UPDATE SET "
            "last_viewed_at = now(), completed_at = CASE WHEN :done THEN "
            "COALESCE(item_progress.completed_at, now()) ELSE NULL END"
        ),
        {"id": uuid7(), "item": item_id, "e": enrollment, "done": completed},
    )
    p = (await session.execute(text(PROGRESS_SQL), {"enrollment": enrollment})).one()
    return {
        "item_id": item_id,
        "completed": completed,
        "progress_pct": percent(p.completed_items, p.required_items),
    }


# --- Building (instructors) -------------------------------------------------------------------


class ModuleBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=4000)
    unlock_at: datetime | None = None
    publish: bool = False


@router.post("/sections/{section_id}/modules", status_code=201)
async def create_module(
    section_id: UUID,
    body: ModuleBody,
    request: Request,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    await _assigned(session, actor, section_id)
    module_id = uuid7()
    position = await session.scalar(
        text(
            "SELECT COALESCE(max(position), 0) + 1 FROM course_modules "
            "WHERE section_id = :s AND deleted_at IS NULL"
        ),
        {"s": section_id},
    )
    await session.execute(
        text(
            "INSERT INTO course_modules (id, section_id, title, description, position, status, "
            "unlock_at, published_at, created_by) VALUES (:id, :s, :title, :d, :pos, :status, "
            ":unlock, CASE WHEN :publish THEN now() END, :by)"
        ),
        {
            "id": module_id,
            "s": section_id,
            "title": body.title,
            "d": body.description,
            "pos": position,
            "status": "published" if body.publish else "draft",
            "unlock": body.unlock_at,
            "publish": body.publish,
            "by": actor.user_id,
        },
    )
    if body.publish:
        await _notify_published(session, section_id, module_id, body.title)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="module.create",
        target_type="course_module",
        target_id=module_id,
        after={"title": body.title, "published": body.publish},
        request_id=request_id(request),
    )
    return {"id": module_id, "position": position}


async def _notify_published(session, section_id: UUID, module_id: UUID, title: str) -> None:
    students = await session.execute(
        text(
            "SELECT student_user_id FROM enrollments WHERE section_id = :s AND status = 'enrolled'"
        ),
        {"s": section_id},
    )
    for student in students.scalars():
        await notify(
            session,
            student,
            "content.published",
            {"section_id": str(section_id), "module_id": str(module_id), "title": title},
        )


async def _module(session, actor: Actor, module_id: UUID):
    row = (
        await session.execute(
            text(
                "SELECT id, section_id, status, title FROM course_modules "
                "WHERE id = :id AND deleted_at IS NULL"
            ),
            {"id": module_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    await _assigned(session, actor, row.section_id)
    return row


class ModulePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=4000)
    unlock_at: datetime | None = None
    clear_unlock: bool = False
    status: Literal["draft", "published"] | None = None


@router.patch("/modules/{module_id}")
async def update_module(
    module_id: UUID,
    body: ModulePatch,
    request: Request,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    module = await _module(session, actor, module_id)
    await session.execute(
        text(
            "UPDATE course_modules SET title = COALESCE(:title, title), "
            "description = COALESCE(:d, description), "
            "unlock_at = CASE WHEN :clear THEN NULL ELSE COALESCE(:unlock, unlock_at) END, "
            "status = COALESCE(:status, status), "
            "published_at = CASE WHEN :status = 'published' AND published_at IS NULL "
            "THEN now() ELSE published_at END, updated_by = :by WHERE id = :id"
        ),
        {
            "id": module_id,
            "title": body.title,
            "d": body.description,
            "unlock": body.unlock_at,
            "clear": body.clear_unlock,
            "status": body.status,
            "by": actor.user_id,
        },
    )
    if body.status == "published" and module.status != "published":
        await _notify_published(session, module.section_id, module_id, body.title or module.title)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="module.update",
        target_type="course_module",
        target_id=module_id,
        after=body.model_dump(mode="json", exclude_none=True),
        request_id=request_id(request),
    )
    return {"id": module_id}


@router.delete("/modules/{module_id}", status_code=204)
async def delete_module(
    module_id: UUID, session: Session, actor: Actor = require("content:write_assigned")
):
    await _module(session, actor, module_id)
    await session.execute(
        text("UPDATE course_modules SET deleted_at = now(), updated_by = :by WHERE id = :id"),
        {"id": module_id, "by": actor.user_id},
    )


class OrderBody(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=500)


async def _reorder(session, table: str, parent: str, parent_id: UUID, ids: list[UUID]) -> None:
    current = {
        r
        for r in (
            await session.execute(
                text(f"SELECT id FROM {table} WHERE {parent} = :p AND deleted_at IS NULL"),
                {"p": parent_id},
            )
        ).scalars()
    }
    if set(ids) != current or len(ids) != len(current):
        raise ApiError(422, "validation_failed", "List every item exactly once.")
    # Two passes keep positions unique without a deferred constraint.
    for position, row_id in enumerate(ids, start=1):
        await session.execute(
            text(f"UPDATE {table} SET position = :p WHERE id = :id"),
            {"p": position + 100000, "id": row_id},
        )
    for position, row_id in enumerate(ids, start=1):
        await session.execute(
            text(f"UPDATE {table} SET position = :p WHERE id = :id"), {"p": position, "id": row_id}
        )


@router.post("/sections/{section_id}/modules/order")
async def order_modules(
    section_id: UUID,
    body: OrderBody,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    await _assigned(session, actor, section_id)
    await _reorder(session, "course_modules", "section_id", section_id, body.ids)
    return {"ids": body.ids}


@router.post("/modules/{module_id}/items/order")
async def order_items(
    module_id: UUID,
    body: OrderBody,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    await _module(session, actor, module_id)
    await _reorder(session, "module_items", "module_id", module_id, body.ids)
    return {"ids": body.ids}


class ItemBody(BaseModel):
    kind: Literal["page", "link", "video", "material", "assessment"]
    title: str = Field(min_length=1, max_length=200)
    body: str | None = Field(None, max_length=50000)
    url: HttpUrl | None = None
    material_id: UUID | None = None
    assessment_id: UUID | None = None
    required: bool = True
    estimated_minutes: int | None = Field(None, ge=1, le=600)

    @model_validator(mode="after")
    def _shape(self):
        need = {
            "page": self.body,
            "link": self.url,
            "video": self.url,
            "material": self.material_id,
            "assessment": self.assessment_id,
        }[self.kind]
        if not need:
            raise ValueError(f"a {self.kind} item needs its content")
        return self


async def _check_refs(session, section_id: UUID, body: ItemBody) -> None:
    for table, value in (
        ("course_materials", body.material_id),
        ("assessments", body.assessment_id),
    ):
        if value and not await session.scalar(
            text(f"SELECT 1 FROM {table} WHERE id = :id AND section_id = :s"),
            {"id": value, "s": section_id},
        ):
            raise ApiError(422, "validation_failed", "Link content from this course offering.")


@router.post("/modules/{module_id}/items", status_code=201)
async def add_item(
    module_id: UUID,
    body: ItemBody,
    request: Request,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    module = await _module(session, actor, module_id)
    await _check_refs(session, module.section_id, body)
    item_id = uuid7()
    position = await session.scalar(
        text(
            "SELECT COALESCE(max(position), 0) + 1 FROM module_items "
            "WHERE module_id = :m AND deleted_at IS NULL"
        ),
        {"m": module_id},
    )
    await session.execute(
        text(
            "INSERT INTO module_items (id, module_id, kind, title, body, url, material_id, "
            "assessment_id, required, estimated_minutes, position, created_by) VALUES (:id, :m, "
            ":kind, :title, :body, :url, :material, :assessment, :required, :minutes, :pos, :by)"
        ),
        {
            "id": item_id,
            "m": module_id,
            "kind": body.kind,
            "title": body.title,
            "body": body.body,
            "url": str(body.url) if body.url else None,
            "material": body.material_id,
            "assessment": body.assessment_id,
            "required": body.required,
            "minutes": body.estimated_minutes,
            "pos": position,
            "by": actor.user_id,
        },
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="module_item.create",
        target_type="module_item",
        target_id=item_id,
        after={"kind": body.kind, "title": body.title},
        request_id=request_id(request),
    )
    return {"id": item_id, "position": position}


async def _item(session, actor: Actor, item_id: UUID):
    row = (
        await session.execute(
            text(
                "SELECT i.id, m.section_id FROM module_items i "
                "JOIN course_modules m ON m.id = i.module_id "
                "WHERE i.id = :id AND i.deleted_at IS NULL"
            ),
            {"id": item_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    await _assigned(session, actor, row.section_id)
    return row


@router.put("/module-items/{item_id}")
async def update_item(
    item_id: UUID,
    body: ItemBody,
    session: Session,
    actor: Actor = require("content:write_assigned"),
):
    item = await _item(session, actor, item_id)
    await _check_refs(session, item.section_id, body)
    await session.execute(
        text(
            "UPDATE module_items SET kind = :kind, title = :title, body = :body, url = :url, "
            "material_id = :material, assessment_id = :assessment, required = :required, "
            "estimated_minutes = :minutes, updated_by = :by WHERE id = :id"
        ),
        {
            "id": item_id,
            "kind": body.kind,
            "title": body.title,
            "body": body.body,
            "url": str(body.url) if body.url else None,
            "material": body.material_id,
            "assessment": body.assessment_id,
            "required": body.required,
            "minutes": body.estimated_minutes,
            "by": actor.user_id,
        },
    )
    return {"id": item_id}


@router.delete("/module-items/{item_id}", status_code=204)
async def delete_item(
    item_id: UUID, session: Session, actor: Actor = require("content:write_assigned")
):
    await _item(session, actor, item_id)
    await session.execute(
        text("UPDATE module_items SET deleted_at = now(), updated_by = :by WHERE id = :id"),
        {"id": item_id, "by": actor.user_id},
    )


# --- Calendar ---------------------------------------------------------------------------------


@router.get("/me/calendar")
async def my_calendar(
    session: Session,
    start: datetime | None = None,
    end: datetime | None = None,
    actor: Actor = require("self:read"),
):
    """Academic calendar events, assessment open and due dates and module unlocks of the
    offerings the user studies or teaches, between ``start`` and ``end`` (default: six weeks)."""
    start = start or datetime.now(UTC) - timedelta(days=7)
    end = end or start + timedelta(days=42)
    if end <= start or end - start > timedelta(days=400):
        raise ApiError(422, "validation_failed", "Use a range of up to 400 days.")
    rows = await session.execute(
        text(
            """
            WITH mine AS (
                SELECT section_id FROM enrollments WHERE student_user_id = :u
                AND status IN ('enrolled', 'completed')
                UNION SELECT section_id FROM section_instructors WHERE instructor_user_id = :u
            ), teaching AS (
                SELECT section_id FROM section_instructors WHERE instructor_user_id = :u
            )
            SELECT 'event' AS kind, ev.type AS subtype, ev.type AS title,
                   CAST(ev.event_date AS timestamptz) AS at, NULL::uuid AS section_id,
                   NULL::text AS course_code, NULL::uuid AS target_id, true AS all_day
            FROM academic_calendar_events ev
            WHERE ev.event_date BETWEEN CAST(:start AS date) AND CAST(:end AS date)
            UNION ALL
            SELECT 'assessment_due', a.type, a.title, a.due_at, a.section_id, c.code, a.id, false
            FROM assessments a JOIN sections s ON s.id = a.section_id
            JOIN courses c ON c.id = s.course_id
            WHERE a.section_id IN (SELECT section_id FROM mine) AND a.due_at BETWEEN :start AND :end
              AND (a.status = 'published' OR a.section_id IN (SELECT section_id FROM teaching))
            UNION ALL
            SELECT 'assessment_opens', a.type, a.title, a.opens_at, a.section_id, c.code, a.id,
                   false
            FROM assessments a JOIN sections s ON s.id = a.section_id
            JOIN courses c ON c.id = s.course_id
            WHERE a.section_id IN (SELECT section_id FROM mine)
              AND a.opens_at BETWEEN :start AND :end AND a.opens_at > a.created_at
              AND (a.status = 'published' OR a.section_id IN (SELECT section_id FROM teaching))
            UNION ALL
            SELECT 'module_unlock', NULL, m.title, m.unlock_at, m.section_id, c.code, m.id, false
            FROM course_modules m JOIN sections s ON s.id = m.section_id
            JOIN courses c ON c.id = s.course_id
            WHERE m.section_id IN (SELECT section_id FROM mine) AND m.deleted_at IS NULL
              AND m.unlock_at BETWEEN :start AND :end
              AND (m.status = 'published' OR m.section_id IN (SELECT section_id FROM teaching))
            ORDER BY at
            """
        ),
        {"u": actor.user_id, "start": start, "end": end},
    )
    return {"start": start, "end": end, "items": [dict(r._mapping) for r in rows]}
