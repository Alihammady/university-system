"""Teaching: assessments, submissions, quizzes, materials, announcements, rosters, attendance.

Students see only published content of sections they are enrolled in; instructors manage only
sections they teach. Row-level security enforces the same rules on enrollments, submissions and
attendance records. Quiz answers (``correct_answer``) never leave the server.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, HttpUrl, model_validator
from sqlalchemy import text

from app.core.api import Idempotency
from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import (
    ANNOUNCEMENT_PUBLISHED,
    ATTENDANCE_RECORDED,
    MATERIAL_PUBLISHED,
    QUIZ_GRADED,
    SUBMISSION_RECEIVED,
)
from app.core.outbox import add_event
from app.modules.audit.service import record
from app.modules.notifications.service import notify
from app.modules.scheduling.router import teaches

router = APIRouter(tags=["teaching"])


async def own_enrollment(session, actor: Actor, section_id: UUID) -> UUID:
    enrollment = await session.scalar(
        text(
            "SELECT id FROM enrollments WHERE student_user_id = :u AND section_id = :s "
            "AND status IN ('enrolled', 'completed')"
        ),
        {"u": actor.user_id, "s": section_id},
    )
    if enrollment is None:
        raise ApiError(403, "forbidden")
    return enrollment


async def assigned(session, actor: Actor, section_id: UUID) -> None:
    if not await teaches(session, actor, section_id):
        raise ApiError(403, "forbidden")


# --- Student side -----------------------------------------------------------------------------


@router.get("/me/assessments")
async def my_assessments(session: Session, actor: Actor = require("assessment:read_own")):
    rows = await session.execute(
        text(
            """
            SELECT a.id, a.section_id, a.type, a.title, a.instructions, a.opens_at, a.due_at,
                   a.max_points, a.time_limit_minutes, a.results_release, c.code AS course_code,
                   c.title_en AS course_title_en, c.title_ar AS course_title_ar,
                   sub.status AS submission_status, sub.submitted_at,
                   CASE WHEN a.results_release = 'immediate' OR (a.results_release = 'after_close'
                        AND a.due_at < now()) THEN sub.auto_score END AS score
            FROM enrollments e
            JOIN sections s ON s.id = e.section_id
            JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            JOIN assessments a ON a.section_id = s.id AND a.status = 'published'
            LEFT JOIN LATERAL (SELECT x.status, x.submitted_at, x.auto_score FROM submissions x
                 WHERE x.assessment_id = a.id AND x.enrollment_id = e.id
                 ORDER BY x.attempt DESC LIMIT 1) sub ON true
            WHERE e.student_user_id = :u AND e.status = 'enrolled'
            ORDER BY a.due_at NULLS LAST
            """
        ),
        {"u": actor.user_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


async def _assessment(session, assessment_id: UUID):
    row = (
        await session.execute(
            text(
                "SELECT a.*, c.code AS course_code FROM assessments a "
                "JOIN sections s ON s.id = a.section_id JOIN courses c ON c.id = s.course_id "
                "WHERE a.id = :id"
            ),
            {"id": assessment_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    return row


@router.get("/assessments/{assessment_id}")
async def get_assessment(assessment_id: UUID, session: Session, actor: Actor = require()):
    a = await _assessment(session, assessment_id)
    instructor = await teaches(session, actor, a.section_id)
    if not instructor:
        if a.status != "published":
            raise ApiError(404, "not_found")
        await own_enrollment(session, actor, a.section_id)
    questions = await session.execute(
        text(
            "SELECT id, type, prompt, options, points, position"
            + (", correct_answer" if instructor else "")
            + " FROM quiz_questions WHERE assessment_id = :id ORDER BY position"
        ),
        {"id": assessment_id},
    )
    data = {k: v for k, v in a._mapping.items() if k not in ("created_by", "updated_by")}
    data["questions"] = [dict(q._mapping) for q in questions]
    data["is_instructor"] = instructor
    return data


class SubmissionBody(BaseModel):
    text: str | None = Field(None, max_length=20000)
    answers: dict[str, Any] | None = None


def _quiz_score(questions, answers: dict[str, Any]) -> Decimal:
    total = Decimal(0)
    for question in questions:
        given = answers.get(str(question.id))
        if given is not None and given == question.correct_answer:
            total += question.points
    return total


@router.post("/assessments/{assessment_id}/submissions", status_code=201)
async def submit(
    assessment_id: UUID,
    body: SubmissionBody,
    request: Request,
    response: Response,
    session: Session,
    actor: Actor = require("submission:write_own"),
):
    """Submit an assignment (text) or a quiz (answers, auto-scored). Quiz submissions require
    ``Idempotency-Key`` (ADR-020)."""
    a = await _assessment(session, assessment_id)
    idempotency = None
    if a.type == "quiz":
        idempotency = Idempotency(session, actor.user_id, request, body.model_dump(mode="json"))
        stored = await idempotency.replay()
        if stored is not None:
            response.status_code = stored[0]
            return stored[1]
    if a.status != "published":
        raise ApiError(404, "not_found")
    enrollment = await own_enrollment(session, actor, a.section_id)
    now = datetime.now(UTC)
    late_hours = 0
    if a.type == "assignment":
        policy = await session.scalar(
            text("SELECT late_policy FROM sections WHERE id = :s"), {"s": a.section_id}
        )
        late_hours = int((policy or {}).get("accept_until_hours", 0))
    if (a.opens_at and now < a.opens_at) or (
        a.due_at and now > a.due_at + timedelta(hours=late_hours)
    ):
        raise ApiError(409, "assessment_closed")
    attempts = await session.scalar(
        text(
            "SELECT count(*) FROM submissions WHERE assessment_id = :a AND enrollment_id = :e "
            "AND status <> 'in_progress'"
        ),
        {"a": assessment_id, "e": enrollment},
    )
    if attempts >= a.max_attempts:
        raise ApiError(409, "already_submitted")
    auto_score = None
    if a.type == "quiz":
        if not body.answers:
            raise ApiError(422, "validation_failed", "Answers are required.")
        questions = (
            await session.execute(
                text(
                    "SELECT id, correct_answer, points FROM quiz_questions WHERE assessment_id = :a"
                ),
                {"a": assessment_id},
            )
        ).all()
        auto_score = _quiz_score(questions, body.answers)
        answers = body.answers
        status = "graded"
    else:
        if not body.text or not body.text.strip():
            raise ApiError(422, "validation_failed", "The submission text is required.")
        answers = {"text": body.text}
        status = "submitted"
    submission_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO submissions (id, assessment_id, enrollment_id, attempt, started_at, "
            "submitted_at, deadline_at, status, auto_score, answers) VALUES (:id, :a, :e, "
            ":attempt, :now, :now, :due, :status, :score, CAST(:answers AS jsonb))"
        ),
        {
            "id": submission_id,
            "a": assessment_id,
            "e": enrollment,
            "attempt": attempts + 1,
            "now": now,
            "due": a.due_at,
            "status": status,
            "score": auto_score,
            "answers": json.dumps(answers),
        },
    )
    add_event(
        session,
        QUIZ_GRADED if a.type == "quiz" else SUBMISSION_RECEIVED,
        ("submission", submission_id),
        {"assessment_id": str(assessment_id)},
        actor_id=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="submission.create",
        target_type="assessment",
        target_id=assessment_id,
        after={"late": bool(a.due_at and now > a.due_at)},
        request_id=request_id(request),
    )
    show = a.results_release == "immediate"
    result = {
        "id": submission_id,
        "status": status,
        "submitted_at": now,
        "late": bool(a.due_at and now > a.due_at),
        "score": auto_score if show else None,
        "max_points": a.max_points,
    }
    if idempotency:
        return await idempotency.store(201, result)
    return result


@router.get("/sections/{section_id}/materials")
async def materials(section_id: UUID, session: Session, actor: Actor = require()):
    instructor = await teaches(session, actor, section_id)
    if not instructor:
        await own_enrollment(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT id, title, kind, url, body, language, published_at FROM course_materials "
            "WHERE section_id = :s AND (published_at IS NOT NULL OR :instructor) "
            "AND (scan_status IS NULL OR scan_status = 'clean') "
            "ORDER BY published_at DESC NULLS FIRST"
        ),
        {"s": section_id, "instructor": instructor},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/me/announcements")
async def my_announcements(session: Session, actor: Actor = require("self:read")):
    rows = await session.execute(
        text(
            """
            SELECT a.id, a.section_id, a.title_en, a.title_ar, a.body_en, a.body_ar,
                   a.published_at, c.code AS course_code
            FROM announcements a
            LEFT JOIN sections s ON s.id = a.section_id
            LEFT JOIN courses c ON c.id = s.course_id
            WHERE a.status = 'published' AND (a.section_id IS NULL
              OR EXISTS (SELECT 1 FROM enrollments e WHERE e.section_id = a.section_id
                         AND e.student_user_id = :u AND e.status = 'enrolled')
              OR EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = a.section_id
                         AND si.instructor_user_id = :u))
            ORDER BY a.published_at DESC LIMIT 30
            """
        ),
        {"u": actor.user_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/me/attendance")
async def my_attendance(session: Session, actor: Actor = require("attendance:read_own")):
    rows = await session.execute(
        text(
            """
            SELECT s.id AS section_id, c.code AS course_code, c.title_en, c.title_ar,
                   count(r.id) AS sessions,
                   count(r.id) FILTER (WHERE r.status = 'present') AS present,
                   count(r.id) FILTER (WHERE r.status = 'late') AS late,
                   count(r.id) FILTER (WHERE r.status = 'absent') AS absent,
                   count(r.id) FILTER (WHERE r.status = 'excused') AS excused,
                   COALESCE(s.attendance_warning_pct, (SELECT (value #>> '{}')::numeric
                     FROM academic_settings WHERE key = 'attendance.warning_pct'), 20)
                     AS warning_pct
            FROM enrollments e
            JOIN sections s ON s.id = e.section_id
            JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            LEFT JOIN attendance_records r ON r.enrollment_id = e.id
            WHERE e.student_user_id = :u AND e.status = 'enrolled'
            GROUP BY s.id, c.code, c.title_en, c.title_ar ORDER BY c.code
            """
        ),
        {"u": actor.user_id},
    )
    items = []
    for row in rows:
        item = dict(row._mapping)
        absence = (item["absent"] / item["sessions"] * 100) if item["sessions"] else 0
        item["absence_pct"] = round(absence, 1)
        item["warning"] = absence >= float(item["warning_pct"])
        items.append(item)
    return {"items": items}


# --- Instructor side --------------------------------------------------------------------------


@router.get("/sections/{section_id}/roster")
async def roster(
    section_id: UUID, session: Session, actor: Actor = require("roster:read_assigned")
):
    await assigned(session, actor, section_id)
    rows = await session.execute(
        text(
            """
            SELECT e.id AS enrollment_id, e.status, u.id AS student_user_id, u.full_name_en,
                   u.full_name_ar, u.email, p.student_number,
                   (SELECT count(*) FILTER (WHERE r.status = 'absent') * 100.0
                      / NULLIF(count(*), 0) FROM attendance_records r
                      WHERE r.enrollment_id = e.id) AS absence_pct
            FROM enrollments e JOIN users u ON u.id = e.student_user_id
            LEFT JOIN student_profiles p ON p.user_id = u.id
            WHERE e.section_id = :s AND e.status IN ('enrolled', 'completed', 'withdrawn')
            ORDER BY u.full_name_en
            """
        ),
        {"s": section_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


@router.get("/sections/{section_id}/attendance")
async def attendance_sessions(
    section_id: UUID, session: Session, actor: Actor = require("attendance:read_assigned")
):
    await assigned(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT a.id, a.meeting_date, count(r.id) AS recorded, "
            "count(r.id) FILTER (WHERE r.status = 'present') AS present, "
            "count(r.id) FILTER (WHERE r.status = 'absent') AS absent, "
            "json_object_agg(r.enrollment_id, r.status) FILTER (WHERE r.id IS NOT NULL) "
            "AS statuses FROM attendance_sessions a LEFT JOIN attendance_records r "
            "ON r.attendance_session_id = a.id WHERE a.section_id = :s "
            "GROUP BY a.id ORDER BY a.meeting_date DESC"
        ),
        {"s": section_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class AttendanceEntry(BaseModel):
    enrollment_id: UUID
    status: Literal["present", "absent", "late", "excused"]


class AttendanceBody(BaseModel):
    meeting_date: date
    records: list[AttendanceEntry] = Field(min_length=1, max_length=500)


@router.post("/sections/{section_id}/attendance", status_code=201)
async def record_attendance(
    section_id: UUID,
    body: AttendanceBody,
    request: Request,
    session: Session,
    actor: Actor = require("attendance:write_assigned"),
):
    await assigned(session, actor, section_id)
    if body.meeting_date > date.today() + timedelta(days=1):
        raise ApiError(422, "validation_failed", "Attendance cannot be recorded for the future.")
    session_id = await session.scalar(
        text(
            "SELECT id FROM attendance_sessions WHERE section_id = :s AND meeting_date = :d "
            "AND section_meeting_id IS NULL"
        ),
        {"s": section_id, "d": body.meeting_date},
    )
    if session_id is None:
        session_id = uuid7()
        await session.execute(
            text(
                "INSERT INTO attendance_sessions (id, section_id, meeting_date, created_by) "
                "VALUES (:id, :s, :d, :by)"
            ),
            {"id": session_id, "s": section_id, "d": body.meeting_date, "by": actor.user_id},
        )
    valid = set(
        (
            await session.execute(
                text("SELECT id FROM enrollments WHERE section_id = :s AND status = 'enrolled'"),
                {"s": section_id},
            )
        ).scalars()
    )
    for entry in body.records:
        if entry.enrollment_id not in valid:
            raise ApiError(422, "validation_failed", "A student is not enrolled in this section.")
        await session.execute(
            text(
                "INSERT INTO attendance_records (id, attendance_session_id, enrollment_id, "
                "status, created_by) VALUES (:id, :sid, :e, :status, :by) "
                "ON CONFLICT (attendance_session_id, enrollment_id) DO UPDATE "
                "SET status = EXCLUDED.status, updated_by = EXCLUDED.created_by"
            ),
            {
                "id": uuid7(),
                "sid": session_id,
                "e": entry.enrollment_id,
                "status": entry.status,
                "by": actor.user_id,
            },
        )
    add_event(
        session,
        ATTENDANCE_RECORDED,
        ("section", section_id),
        {"meeting_date": body.meeting_date.isoformat()},
        actor_id=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="attendance.record",
        target_type="section",
        target_id=section_id,
        after={"date": body.meeting_date.isoformat(), "count": len(body.records)},
        request_id=request_id(request),
    )
    return {"attendance_session_id": session_id, "recorded": len(body.records)}


@router.get("/sections/{section_id}/assessments")
async def section_assessments(
    section_id: UUID, session: Session, actor: Actor = require("section:read_assigned")
):
    await assigned(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT a.id, a.type, a.title, a.status, a.opens_at, a.due_at, a.max_points, "
            "(SELECT count(*) FROM submissions x WHERE x.assessment_id = a.id "
            " AND x.status <> 'in_progress') AS submissions FROM assessments a "
            "WHERE a.section_id = :s ORDER BY a.due_at NULLS LAST"
        ),
        {"s": section_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class QuestionBody(BaseModel):
    type: Literal["mcq", "true_false"]
    prompt: str = Field(min_length=1, max_length=2000)
    options: list[str] | None = Field(None, max_length=10)
    correct_answer: int | bool
    points: Decimal = Field(Decimal(1), gt=0, le=100)

    @model_validator(mode="after")
    def _shape(self):
        if self.type == "mcq":
            if not self.options or len(self.options) < 2:
                raise ValueError("a multiple-choice question needs at least two options")
            if isinstance(self.correct_answer, bool) or not (
                0 <= self.correct_answer < len(self.options)
            ):
                raise ValueError("correct_answer must be the index of an option")
        elif not isinstance(self.correct_answer, bool):
            raise ValueError("a true/false answer must be true or false")
        return self


class AssessmentBody(BaseModel):
    type: Literal["assignment", "quiz"]
    title: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(None, max_length=10000)
    opens_at: datetime | None = None
    due_at: datetime
    max_points: Decimal = Field(gt=0, le=1000)
    time_limit_minutes: int | None = Field(None, ge=1, le=600)
    results_release: Literal["immediate", "after_close", "manual"] = "after_close"
    publish: bool = True
    questions: list[QuestionBody] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _quiz_has_questions(self):
        if self.type == "quiz" and not self.questions:
            raise ValueError("a quiz needs at least one question")
        if self.opens_at and self.opens_at >= self.due_at:
            raise ValueError("opens_at must be before due_at")
        return self


@router.post("/sections/{section_id}/assessments", status_code=201)
async def create_assessment(
    section_id: UUID,
    body: AssessmentBody,
    request: Request,
    session: Session,
    actor: Actor = require("assessment:write_assigned"),
):
    await assigned(session, actor, section_id)
    assessment_id = uuid7()
    max_points = body.max_points
    if body.type == "quiz":
        max_points = sum((q.points for q in body.questions), Decimal(0))
    await session.execute(
        text(
            "INSERT INTO assessments (id, section_id, type, title, instructions, status, "
            "opens_at, due_at, max_points, time_limit_minutes, max_attempts, results_release, "
            "created_by) VALUES (:id, :s, :type, :title, :instructions, :status, :opens, :due, "
            ":max, :limit, 1, :release, :by)"
        ),
        {
            "id": assessment_id,
            "s": section_id,
            "type": body.type,
            "title": body.title,
            "instructions": body.instructions,
            "status": "published" if body.publish else "draft",
            "opens": body.opens_at or datetime.now(UTC),
            "due": body.due_at,
            "max": max_points,
            "limit": body.time_limit_minutes,
            "release": body.results_release,
            "by": actor.user_id,
        },
    )
    for position, question in enumerate(body.questions, start=1):
        await session.execute(
            text(
                "INSERT INTO quiz_questions (id, assessment_id, type, prompt, options, "
                "correct_answer, points, position) VALUES (:id, :a, :type, :prompt, "
                "CAST(:options AS jsonb), CAST(:answer AS jsonb), :points, :position)"
            ),
            {
                "id": uuid7(),
                "a": assessment_id,
                "type": question.type,
                "prompt": question.prompt,
                "options": json.dumps(question.options) if question.options else None,
                "answer": json.dumps(question.correct_answer),
                "points": question.points,
                "position": position,
            },
        )
    if body.publish:
        await _notify_section(
            session,
            section_id,
            "assessment.published",
            {"assessment_id": str(assessment_id), "title": body.title},
        )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="assessment.create",
        target_type="assessment",
        target_id=assessment_id,
        after={"type": body.type, "title": body.title},
        request_id=request_id(request),
    )
    return {"id": assessment_id}


@router.get("/assessments/{assessment_id}/submissions")
async def assessment_submissions(
    assessment_id: UUID, session: Session, actor: Actor = require("submission:read_assigned")
):
    a = await _assessment(session, assessment_id)
    await assigned(session, actor, a.section_id)
    rows = await session.execute(
        text(
            "SELECT x.id, x.attempt, x.status, x.submitted_at, x.deadline_at, x.auto_score, "
            "x.answers, (x.deadline_at IS NOT NULL AND x.submitted_at > x.deadline_at) AS late, "
            "u.full_name_en, u.full_name_ar, p.student_number FROM submissions x "
            "JOIN enrollments e ON e.id = x.enrollment_id JOIN users u ON u.id = e.student_user_id "
            "LEFT JOIN student_profiles p ON p.user_id = u.id WHERE x.assessment_id = :a "
            "ORDER BY u.full_name_en"
        ),
        {"a": assessment_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


async def _notify_section(session, section_id: UUID, type_: str, payload: dict) -> None:
    students = await session.execute(
        text(
            "SELECT student_user_id FROM enrollments WHERE section_id = :s AND status = 'enrolled'"
        ),
        {"s": section_id},
    )
    for student in students.scalars():
        await notify(session, student, type_, payload)


class AnnouncementBody(BaseModel):
    title_en: str | None = Field(None, max_length=200)
    title_ar: str | None = Field(None, max_length=200)
    body_en: str | None = Field(None, max_length=10000)
    body_ar: str | None = Field(None, max_length=10000)

    @model_validator(mode="after")
    def _has_text(self):
        if not (self.title_en or self.title_ar) or not (self.body_en or self.body_ar):
            raise ValueError("a title and a body are required in at least one language")
        return self


@router.post("/sections/{section_id}/announcements", status_code=201)
async def announce(
    section_id: UUID,
    body: AnnouncementBody,
    request: Request,
    session: Session,
    actor: Actor = require("announcement:write_assigned"),
):
    await assigned(session, actor, section_id)
    announcement_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO announcements (id, section_id, title_en, title_ar, body_en, body_ar, "
            "status, published_at, created_by) VALUES (:id, :s, :te, :ta, :be, :ba, "
            "'published', now(), :by)"
        ),
        {
            "id": announcement_id,
            "s": section_id,
            "te": body.title_en,
            "ta": body.title_ar,
            "be": body.body_en,
            "ba": body.body_ar,
            "by": actor.user_id,
        },
    )
    add_event(
        session,
        ANNOUNCEMENT_PUBLISHED,
        ("announcement", announcement_id),
        {"section_id": str(section_id)},
        actor_id=actor.user_id,
    )
    await _notify_section(
        session,
        section_id,
        "announcement.published",
        {"announcement_id": str(announcement_id), "title": body.title_en or body.title_ar},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="announcement.publish",
        target_type="announcement",
        target_id=announcement_id,
        request_id=request_id(request),
    )
    return {"id": announcement_id}


class MaterialBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["link", "text"]
    url: HttpUrl | None = None
    body: str | None = Field(None, max_length=50000)
    language: Literal["en", "ar"] | None = None

    @model_validator(mode="after")
    def _content(self):
        if self.kind == "link" and not self.url:
            raise ValueError("a link needs a url")
        if self.kind == "text" and not self.body:
            raise ValueError("a text material needs a body")
        return self


@router.post("/sections/{section_id}/materials", status_code=201)
async def add_material(
    section_id: UUID,
    body: MaterialBody,
    request: Request,
    session: Session,
    actor: Actor = require("assessment:write_assigned"),
):
    """Publish a link or text material. File uploads need object storage (MinIO), which is not
    part of this MVP build."""
    await assigned(session, actor, section_id)
    material_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO course_materials (id, section_id, title, kind, url, body, language, "
            "published_at, created_by) VALUES (:id, :s, :title, :kind, :url, :body, :lang, "
            "now(), :by)"
        ),
        {
            "id": material_id,
            "s": section_id,
            "title": body.title,
            "kind": body.kind,
            "url": str(body.url) if body.url else None,
            "body": body.body if body.kind == "text" else None,
            "lang": body.language,
            "by": actor.user_id,
        },
    )
    add_event(
        session,
        MATERIAL_PUBLISHED,
        ("material", material_id),
        {"section_id": str(section_id)},
        actor_id=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="material.publish",
        target_type="material",
        target_id=material_id,
        request_id=request_id(request),
    )
    return {"id": material_id}
