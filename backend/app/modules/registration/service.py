"""Registration rules (requirements §3.3, architecture §4.2, ADR-020, ADR-021).

Enrolling locks the section row (``SELECT … FOR UPDATE``) so two students can never take the
last seat. Checks, in order: window open, no active hold, not already enrolled in the course,
prerequisites passed (or in progress this term), credit limit, no time conflict, seat available
(otherwise the waitlist). Dropping releases the seat and promotes the first waitlisted student
in the same transaction; the Core API owns that change (ADR-024).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7
from app.core.errors import ApiError
from app.core.events import ENROLLMENT_CHANGED, SEAT_RELEASED, WAITLIST_PROMOTED
from app.core.outbox import add_event
from app.modules.notifications.service import notify

ACTIVE = ("enrolled",)


async def setting(session: AsyncSession, key: str, default):
    value = await session.scalar(
        text("SELECT value FROM academic_settings WHERE key = :k"), {"k": key}
    )
    return default if value is None else value


async def window_open(session: AsyncSession, semester_id: UUID) -> bool:
    return bool(
        await session.scalar(
            text(
                "SELECT 1 FROM registration_windows WHERE semester_id = :s "
                "AND now() BETWEEN opens_at AND closes_at"
            ),
            {"s": semester_id},
        )
    )


async def active_holds(session: AsyncSession, student: UUID) -> list[dict]:
    rows = await session.execute(
        text(
            "SELECT id, type, reason, created_at FROM registration_holds "
            "WHERE student_user_id = :u AND released_at IS NULL ORDER BY created_at"
        ),
        {"u": student},
    )
    return [dict(r._mapping) for r in rows]


async def missing_prerequisites(session: AsyncSession, student: UUID, course: UUID) -> list[str]:
    """Prerequisite course codes not passed (published grade at or above ``min_grade``) and not
    in progress in the active semester."""
    rows = await session.execute(
        text(
            """
            SELECT p.code FROM course_prerequisites cp
            JOIN courses p ON p.id = cp.prerequisite_course_id
            WHERE cp.course_id = :course AND NOT EXISTS (
                SELECT 1 FROM enrollments e
                JOIN sections s ON s.id = e.section_id
                JOIN semesters t ON t.id = s.semester_id
                LEFT JOIN final_grades g ON g.enrollment_id = e.id AND g.status = 'published'
                WHERE e.student_user_id = :student AND s.course_id = p.id AND (
                    (e.status = 'enrolled' AND t.status = 'active')
                    OR g.grade_points >= COALESCE((
                        SELECT ge.grade_points FROM grade_scale_entries ge
                        JOIN grade_scales gs ON gs.id = ge.grade_scale_id
                        WHERE gs.name = 'default_4_0' AND ge.letter = cp.min_grade), 0.01)
                )
            ) ORDER BY p.code
            """
        ),
        {"course": course, "student": student},
    )
    return list(rows.scalars())


async def lock_section(session: AsyncSession, section_id: UUID):
    row = (
        await session.execute(
            text(
                "SELECT s.id, s.course_id, s.semester_id, s.capacity, s.enrolled_count, "
                "s.waitlist_capacity, s.status, c.credits, c.code FROM sections s "
                "JOIN courses c ON c.id = s.course_id WHERE s.id = :id FOR UPDATE OF s"
            ),
            {"id": section_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    return row


async def check_rules(session: AsyncSession, student: UUID, section) -> None:
    if section.status != "open":
        raise ApiError(409, "registration_closed", "This section is not open for registration.")
    if not await window_open(session, section.semester_id):
        raise ApiError(409, "registration_closed")
    if await active_holds(session, student):
        raise ApiError(409, "registration_hold")
    same_course = await session.scalar(
        text(
            "SELECT 1 FROM enrollments e JOIN sections s ON s.id = e.section_id "
            "WHERE e.student_user_id = :u AND s.course_id = :c AND s.semester_id = :sem "
            "AND e.status = 'enrolled'"
        ),
        {"u": student, "c": section.course_id, "sem": section.semester_id},
    )
    if same_course:
        raise ApiError(409, "already_enrolled")
    missing = await missing_prerequisites(session, student, section.course_id)
    if missing:
        raise ApiError(409, "prerequisite_missing", ", ".join(missing))
    credits = await session.scalar(
        text(
            "SELECT COALESCE(sum(c.credits), 0) FROM enrollments e "
            "JOIN sections s ON s.id = e.section_id JOIN courses c ON c.id = s.course_id "
            "WHERE e.student_user_id = :u AND s.semester_id = :sem AND e.status = 'enrolled'"
        ),
        {"u": student, "sem": section.semester_id},
    )
    maximum = int(await setting(session, "registration.max_credits_per_term", 18))
    if credits + section.credits > maximum:
        raise ApiError(409, "credit_limit", f"{credits} + {section.credits} > {maximum}")
    conflict = await session.scalar(
        text(
            """
            SELECT c.code FROM section_meetings mine
            JOIN enrollments e ON e.section_id = mine.section_id
            JOIN sections s ON s.id = e.section_id
            JOIN courses c ON c.id = s.course_id
            JOIN section_meetings target ON target.section_id = :target
            WHERE e.student_user_id = :u AND e.status = 'enrolled' AND s.semester_id = :sem
              AND mine.weekday = target.weekday
              AND mine.start_time < target.end_time AND target.start_time < mine.end_time
            LIMIT 1
            """
        ),
        {"u": student, "target": section.id, "sem": section.semester_id},
    )
    if conflict:
        raise ApiError(409, "schedule_conflict", conflict)


async def _insert_enrollment(session, student: UUID, section_id: UUID, source: str) -> UUID:
    existing = await session.scalar(
        text("SELECT id FROM enrollments WHERE student_user_id = :u AND section_id = :s"),
        {"u": student, "s": section_id},
    )
    if existing:
        await session.execute(
            text(
                "UPDATE enrollments SET status = 'enrolled', source = :src, enrolled_at = now() "
                "WHERE id = :id"
            ),
            {"id": existing, "src": source},
        )
        enrollment_id = existing
    else:
        enrollment_id = uuid7()
        await session.execute(
            text(
                "INSERT INTO enrollments (id, student_user_id, section_id, status, source) "
                "VALUES (:id, :u, :s, 'enrolled', :src)"
            ),
            {"id": enrollment_id, "u": student, "s": section_id, "src": source},
        )
    await session.execute(
        text("UPDATE sections SET enrolled_count = enrolled_count + 1 WHERE id = :s"),
        {"s": section_id},
    )
    return enrollment_id


async def enroll(
    session: AsyncSession, student: UUID, section_id: UUID, *, join_waitlist: bool, actor: UUID
) -> dict:
    section = await lock_section(session, section_id)
    await check_rules(session, student, section)
    if section.enrolled_count < section.capacity:
        enrollment_id = await _insert_enrollment(session, student, section_id, "self")
        add_event(
            session,
            ENROLLMENT_CHANGED,
            ("enrollment", enrollment_id),
            {"section_id": str(section_id), "status": "enrolled"},
            actor_id=actor,
        )
        return {"result": "enrolled", "enrollment_id": enrollment_id, "course_code": section.code}
    if not join_waitlist:
        raise ApiError(409, "section_full")
    waiting = await session.scalar(
        text(
            "SELECT 1 FROM waitlist_entries WHERE section_id = :s AND student_user_id = :u "
            "AND status = 'active'"
        ),
        {"s": section_id, "u": student},
    )
    if waiting:
        raise ApiError(409, "already_waitlisted")
    length = await session.scalar(
        text("SELECT count(*) FROM waitlist_entries WHERE section_id = :s AND status = 'active'"),
        {"s": section_id},
    )
    if length >= section.waitlist_capacity:
        raise ApiError(409, "section_full", "The waitlist is also full.")
    position = length + 1
    await session.execute(
        text(
            "INSERT INTO waitlist_entries (id, section_id, student_user_id, position, status) "
            "VALUES (:id, :s, :u, :p, 'active')"
        ),
        {"id": uuid7(), "s": section_id, "u": student, "p": position},
    )
    return {"result": "waitlisted", "position": position, "course_code": section.code}


@asynccontextmanager
async def acting_as_student(session: AsyncSession, student: UUID):
    """Evaluate eligibility with the waitlisted student's own RLS visibility, then restore."""
    previous = (
        await session.execute(
            text(
                "SELECT current_setting('app.current_user_id', true), "
                "current_setting('app.current_roles', true)"
            )
        )
    ).one()
    await session.execute(
        text(
            "SELECT set_config('app.current_user_id', :u, true), "
            "set_config('app.current_roles', 'student', true)"
        ),
        {"u": str(student)},
    )
    try:
        yield
    finally:
        await session.execute(
            text(
                "SELECT set_config('app.current_user_id', :u, true), "
                "set_config('app.current_roles', :r, true)"
            ),
            {"u": previous[0] or "", "r": previous[1] or ""},
        )


async def promote_waitlist(session: AsyncSession, section_id: UUID, actor: UUID) -> UUID | None:
    """Fill a free seat from the waitlist (first active entry that still passes the rules)."""
    section = await lock_section(session, section_id)
    if section.enrolled_count >= section.capacity:
        return None
    entries = await session.execute(
        text(
            "SELECT id, student_user_id FROM waitlist_entries WHERE section_id = :s "
            "AND status = 'active' ORDER BY position FOR UPDATE"
        ),
        {"s": section_id},
    )
    for entry_id, student in entries.all():
        savepoint = await session.begin_nested()
        try:
            async with acting_as_student(session, student):
                await check_rules(session, student, section)
        except ApiError:
            await savepoint.rollback()
            continue
        await savepoint.commit()
        await session.execute(
            text("UPDATE waitlist_entries SET status = 'promoted' WHERE id = :id"), {"id": entry_id}
        )
        enrollment_id = await _insert_enrollment(session, student, section_id, "self")
        await _renumber(session, section_id)
        add_event(
            session,
            WAITLIST_PROMOTED,
            ("enrollment", enrollment_id),
            {"section_id": str(section_id), "student_user_id": str(student)},
            actor_id=actor,
        )
        await notify(
            session,
            student,
            "waitlist.promoted",
            {"section_id": str(section_id), "course_code": section.code},
        )
        return student
    return None


async def _renumber(session: AsyncSession, section_id: UUID) -> None:
    """Close the gaps in active positions (positions are unique per section)."""
    await session.execute(
        text(
            "UPDATE waitlist_entries SET position = position + 1000000 WHERE section_id = :s "
            "AND status = 'active'"
        ),
        {"s": section_id},
    )
    await session.execute(
        text(
            "UPDATE waitlist_entries w SET position = n.rn FROM (SELECT id, row_number() OVER "
            "(ORDER BY position) AS rn FROM waitlist_entries WHERE section_id = :s "
            "AND status = 'active') n WHERE w.id = n.id"
        ),
        {"s": section_id},
    )


async def drop(session: AsyncSession, enrollment_id: UUID, student: UUID, actor: UUID) -> dict:
    row = (
        await session.execute(
            text(
                "SELECT e.id, e.section_id, e.status, s.semester_id FROM enrollments e "
                "JOIN sections s ON s.id = e.section_id "
                "WHERE e.id = :id AND e.student_user_id = :u"
            ),
            {"id": enrollment_id, "u": student},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    if row.status != "enrolled" or not await window_open(session, row.semester_id):
        raise ApiError(409, "not_droppable")
    await lock_section(session, row.section_id)
    await session.execute(
        text("UPDATE enrollments SET status = 'dropped' WHERE id = :id"), {"id": enrollment_id}
    )
    await session.execute(
        text("UPDATE sections SET enrolled_count = enrolled_count - 1 WHERE id = :s"),
        {"s": row.section_id},
    )
    add_event(
        session,
        SEAT_RELEASED,
        ("section", row.section_id),
        {"enrollment_id": str(enrollment_id)},
        actor_id=actor,
    )
    promoted = await promote_waitlist(session, row.section_id, actor)
    return {"result": "dropped", "promoted_student": promoted}


async def leave_waitlist(session: AsyncSession, section_id: UUID, student: UUID) -> None:
    updated = await session.execute(
        text(
            "UPDATE waitlist_entries SET status = 'cancelled' WHERE section_id = :s "
            "AND student_user_id = :u AND status = 'active'"
        ),
        {"s": section_id, "u": student},
    )
    if updated.rowcount == 0:
        raise ApiError(404, "not_found")
    await _renumber(session, section_id)
