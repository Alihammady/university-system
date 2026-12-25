"""Teaching: assessments, submissions, quizzes, materials, announcements, rosters, attendance.

Students see only published content of sections they are enrolled in; instructors manage only
sections they teach. Row-level security enforces the same rules on enrollments, submissions and
attendance records. Quiz answers (``correct_answer``) never leave the server.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, Field, HttpUrl, model_validator
from sqlalchemy import text

from app.core import scanning, storage
from app.core.api import Idempotency
from app.core.config import get_settings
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
from app.modules.teaching.quiz import QuestionBody, draw, scaled, score_attempt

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
                   a.max_attempts, sub.status AS submission_status, sub.submitted_at,
                   CASE WHEN sub.manual_score IS NOT NULL THEN sub.manual_score
                        WHEN a.results_release = 'immediate' OR (a.results_release = 'after_close'
                        AND a.due_at < now()) THEN sub.auto_score END AS score,
                   sub.feedback IS NOT NULL AS has_feedback
            FROM enrollments e
            JOIN sections s ON s.id = e.section_id
            JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
            JOIN courses c ON c.id = s.course_id
            JOIN assessments a ON a.section_id = s.id AND a.status = 'published'
            LEFT JOIN LATERAL (SELECT x.status, x.submitted_at, x.auto_score, x.manual_score,
                 x.feedback FROM submissions x
                 WHERE x.assessment_id = a.id AND x.enrollment_id = e.id
                 ORDER BY COALESCE(x.manual_score, x.auto_score) DESC NULLS LAST, x.attempt DESC
                 LIMIT 1) sub ON true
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


def released(a) -> bool:
    """Whether students may see quiz scores and correct answers now."""
    return a.results_release == "immediate" or (
        a.results_release == "after_close" and a.due_at is not None and a.due_at < datetime.now(UTC)
    )


@router.get("/assessments/{assessment_id}")
async def get_assessment(assessment_id: UUID, session: Session, actor: Actor = require()):
    """Instructors get every question with its answer. Students get the assessment and their
    attempts; quiz questions come only from a started attempt (server-side timing, ADR-026)."""
    a = await _assessment(session, assessment_id)
    instructor = await teaches(session, actor, a.section_id)
    data = {k: v for k, v in a._mapping.items() if k not in ("created_by", "updated_by")}
    data["is_instructor"] = instructor
    if instructor:
        questions = await session.execute(
            text(
                "SELECT id, type, prompt, options, points, position, explanation, "
                "correct_answer, bank_question_id FROM quiz_questions "
                "WHERE assessment_id = :id ORDER BY position"
            ),
            {"id": assessment_id},
        )
        data["questions"] = [dict(q._mapping) for q in questions]
        return data
    if a.status != "published":
        raise ApiError(404, "not_found")
    enrollment = await own_enrollment(session, actor, a.section_id)
    data["questions"] = []
    data["question_count"] = a.draw_count or await session.scalar(
        text("SELECT count(*) FROM quiz_questions WHERE assessment_id = :id"),
        {"id": assessment_id},
    )
    data["attempts"] = await _attempts(session, a, enrollment)
    return data


async def _submission_files(session, submission_ids: list[UUID]) -> dict[UUID, list[dict]]:
    """The downloadable files of each submission, in upload order."""
    if not submission_ids:
        return {}
    rows = await session.execute(
        text(
            "SELECT id, submission_id, filename, size_bytes FROM submission_files "
            "WHERE submission_id = ANY(:ids) AND scan_status = 'clean' ORDER BY created_at, id"
        ),
        {"ids": submission_ids},
    )
    files: dict[UUID, list[dict]] = {}
    for r in rows:
        files.setdefault(r.submission_id, []).append(
            {"id": r.id, "filename": r.filename, "size_bytes": r.size_bytes}
        )
    return files


async def _attempts(session, a, enrollment: UUID) -> list[dict]:
    show = released(a)
    rows = (
        await session.execute(
            text(
                "SELECT id, attempt, status, started_at, submitted_at, deadline_at, auto_score, "
                "manual_score, feedback, graded_at, answers FROM submissions "
                "WHERE assessment_id = :a AND enrollment_id = :e ORDER BY attempt"
            ),
            {"a": a.id, "e": enrollment},
        )
    ).all()
    files = await _submission_files(session, [r.id for r in rows]) if a.type != "quiz" else {}
    items = []
    for r in rows:
        item = {
            "id": r.id,
            "attempt": r.attempt,
            "status": r.status,
            "started_at": r.started_at,
            "submitted_at": r.submitted_at,
            "deadline_at": r.deadline_at,
            "score": r.manual_score
            if r.manual_score is not None
            else (r.auto_score if show else None),
            "feedback": r.feedback,
            "graded_at": r.graded_at,
        }
        if a.type != "quiz":
            item["text"] = (r.answers or {}).get("text")
            item["files"] = files.get(r.id, [])
        items.append(item)
    return items


@router.post("/assessments/{assessment_id}/attempts", status_code=201)
async def start_attempt(
    assessment_id: UUID,
    request: Request,
    session: Session,
    actor: Actor = require("submission:write_own"),
):
    """Start (or resume) a quiz attempt: the server draws and orders the questions and sets
    the deadline from the time limit. Answers are submitted to ``/submissions``."""
    a = await _assessment(session, assessment_id)
    if a.type != "quiz" or a.status != "published":
        raise ApiError(404, "not_found")
    enrollment = await own_enrollment(session, actor, a.section_id)
    now = datetime.now(UTC)
    if (a.opens_at and now < a.opens_at) or (a.due_at and now > a.due_at):
        raise ApiError(409, "assessment_closed")
    current = (
        await session.execute(
            text(
                "SELECT id, attempt, started_at, deadline_at, question_ids FROM submissions "
                "WHERE assessment_id = :a AND enrollment_id = :e AND status = 'in_progress'"
            ),
            {"a": assessment_id, "e": enrollment},
        )
    ).one_or_none()
    if current is not None and await _close_if_expired(session, current, now):
        current = None
    if current is None:
        used = await session.scalar(
            text(
                "SELECT count(*) FROM submissions WHERE assessment_id = :a AND enrollment_id = :e"
            ),
            {"a": assessment_id, "e": enrollment},
        )
        if used >= a.max_attempts:
            raise ApiError(409, "already_submitted")
        ids = [
            str(i)
            for i in (
                await session.execute(
                    text(
                        "SELECT id FROM quiz_questions WHERE assessment_id = :a ORDER BY position"
                    ),
                    {"a": assessment_id},
                )
            ).scalars()
        ]
        order = draw(ids, a.draw_count, a.shuffle)
        deadline = a.due_at
        if a.time_limit_minutes:
            limit = now + timedelta(minutes=a.time_limit_minutes)
            deadline = min(limit, a.due_at) if a.due_at else limit
        submission_id = uuid7()
        await session.execute(
            text(
                "INSERT INTO submissions (id, assessment_id, enrollment_id, attempt, started_at, "
                "deadline_at, status, question_ids) VALUES (:id, :a, :e, :n, :now, :deadline, "
                "'in_progress', CAST(:ids AS jsonb))"
            ),
            {
                "id": submission_id,
                "a": assessment_id,
                "e": enrollment,
                "n": used + 1,
                "now": now,
                "deadline": deadline,
                "ids": json.dumps(order),
            },
        )
        current_id, attempt, started, deadline_at = submission_id, used + 1, now, deadline
    else:
        current_id, attempt, started, deadline_at = (
            current.id,
            current.attempt,
            current.started_at,
            current.deadline_at,
        )
        order = current.question_ids or []
    rows = await session.execute(
        text(
            "SELECT id, type, prompt, options, points FROM quiz_questions "
            "WHERE assessment_id = :a AND id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"a": assessment_id, "ids": order},
    )
    by_id = {str(r.id): dict(r._mapping) for r in rows}
    return {
        "id": current_id,
        "attempt": attempt,
        "started_at": started,
        "deadline_at": deadline_at,
        "max_attempts": a.max_attempts,
        "questions": [by_id[i] for i in order if i in by_id],
    }


@router.get("/assessments/{assessment_id}/review")
async def review_attempts(
    assessment_id: UUID, session: Session, actor: Actor = require("submission:write_own")
):
    """After results are released: each attempt's answers with the correct answers and
    explanations."""
    a = await _assessment(session, assessment_id)
    if a.status != "published":
        raise ApiError(404, "not_found")
    enrollment = await own_enrollment(session, actor, a.section_id)
    if a.type != "quiz" or not released(a):
        raise ApiError(409, "invalid_state", "Results are not released yet.")
    questions = {
        str(q.id): q
        for q in (
            await session.execute(
                text(
                    "SELECT id, type, prompt, options, points, correct_answer, explanation "
                    "FROM quiz_questions WHERE assessment_id = :a ORDER BY position"
                ),
                {"a": assessment_id},
            )
        ).all()
    }
    from app.modules.teaching.quiz import score_question

    out = []
    for attempt in await session.execute(
        text(
            "SELECT id, attempt, answers, question_ids, auto_score, manual_score, feedback "
            "FROM submissions WHERE assessment_id = :a AND enrollment_id = :e "
            "AND status <> 'in_progress' ORDER BY attempt"
        ),
        {"a": assessment_id, "e": enrollment},
    ):
        answers = attempt.answers or {}
        ids = attempt.question_ids or list(questions)
        out.append(
            {
                "attempt": attempt.attempt,
                "score": attempt.manual_score
                if attempt.manual_score is not None
                else attempt.auto_score,
                "feedback": attempt.feedback,
                "questions": [
                    {
                        "id": q.id,
                        "type": q.type,
                        "prompt": q.prompt,
                        "options": q.options,
                        "points": q.points,
                        "given": answers.get(i),
                        "correct_answer": q.correct_answer,
                        "explanation": q.explanation,
                        "earned": score_question(
                            q.type, q.correct_answer, answers.get(i), q.points
                        ),
                    }
                    for i in ids
                    if (q := questions.get(i)) is not None
                ],
            }
        )
    return {"max_points": a.max_points, "attempts": out}


class SubmissionBody(BaseModel):
    text: str | None = Field(None, max_length=20000)
    answers: dict[str, Any] | None = None


DEADLINE_GRACE = timedelta(seconds=60)  # network latency after the timer ends


async def _close_if_expired(session, attempt, now: datetime) -> bool:
    """Close an attempt whose time ran out without a submission (the browser was closed): it
    counts as submitted with no answers, so the student can start their next attempt."""
    if attempt.deadline_at is None or now <= attempt.deadline_at + DEADLINE_GRACE:
        return False
    await session.execute(
        text(
            "UPDATE submissions SET status = 'graded', submitted_at = deadline_at, auto_score = 0, "
            "answers = '{}'::jsonb WHERE id = :id AND status = 'in_progress'"
        ),
        {"id": attempt.id},
    )
    return True


async def _check_open(session, a, now: datetime) -> None:
    """Submissions are accepted from ``opens_at`` until ``due_at``, extended for assignments by
    the section's late policy (``accept_until_hours``)."""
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


async def _finished_attempts(session, assessment_id: UUID, enrollment: UUID) -> int:
    return await session.scalar(
        text(
            "SELECT count(*) FROM submissions WHERE assessment_id = :a AND enrollment_id = :e "
            "AND status <> 'in_progress'"
        ),
        {"a": assessment_id, "e": enrollment},
    )


async def _new_submission(
    session, a, enrollment: UUID, attempt: int, now: datetime, status: str, answers, score=None
) -> UUID:
    submission_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO submissions (id, assessment_id, enrollment_id, attempt, started_at, "
            "submitted_at, deadline_at, status, auto_score, answers) VALUES (:id, :a, :e, "
            ":attempt, :now, :now, :due, :status, :score, CAST(:answers AS jsonb))"
        ),
        {
            "id": submission_id,
            "a": a.id,
            "e": enrollment,
            "attempt": attempt,
            "now": now,
            "due": a.due_at if a.due_at and a.due_at > now else None,
            "status": status,
            "score": score,
            "answers": json.dumps(answers),
        },
    )
    return submission_id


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
    await _check_open(session, a, now)
    attempts = await _finished_attempts(session, assessment_id, enrollment)
    if a.type == "assignment" and attempts >= a.max_attempts:
        raise ApiError(409, "already_submitted")
    auto_score = None
    in_progress = None
    if a.type == "quiz":
        in_progress = (
            await session.execute(
                text(
                    "SELECT id, attempt, deadline_at, question_ids FROM submissions "
                    "WHERE assessment_id = :a AND enrollment_id = :e AND status = 'in_progress'"
                ),
                {"a": assessment_id, "e": enrollment},
            )
        ).one_or_none()
    if in_progress is None and attempts >= a.max_attempts:
        raise ApiError(409, "already_submitted")
    if a.type == "quiz" and in_progress is None and (a.time_limit_minutes or a.draw_count):
        # Timed and bank-drawn quizzes are answered only inside a server-started attempt.
        raise ApiError(409, "invalid_state", "Start an attempt first.")
    if a.type == "quiz":
        if not body.answers:
            raise ApiError(422, "validation_failed", "Answers are required.")
        if in_progress and await _close_if_expired(session, in_progress, now):
            await session.commit()  # keep the closed attempt, then report the expiry
            raise ApiError(409, "assessment_closed", "The time limit for this attempt has passed.")
        ids = in_progress.question_ids if in_progress and in_progress.question_ids else None
        questions = (
            await session.execute(
                text(
                    "SELECT id, type, correct_answer, points FROM quiz_questions "
                    "WHERE assessment_id = :a "
                    "AND (CAST(:ids AS uuid[]) IS NULL OR id = ANY(CAST(:ids AS uuid[])))"
                ),
                {"a": assessment_id, "ids": ids},
            )
        ).all()
        earned, possible = score_attempt(questions, body.answers)
        auto_score = scaled(earned, possible, a.max_points)
        answers = {str(q.id): body.answers.get(str(q.id)) for q in questions}
        status = "graded"
    else:
        if not body.text or not body.text.strip():
            raise ApiError(422, "validation_failed", "The submission text is required.")
        answers = {"text": body.text}
        status = "submitted"
    if in_progress is not None:
        submission_id = in_progress.id
        await session.execute(
            text(
                "UPDATE submissions SET submitted_at = :now, status = :status, "
                "auto_score = :score, answers = CAST(:answers AS jsonb) WHERE id = :id"
            ),
            {
                "id": submission_id,
                "now": now,
                "status": status,
                "score": auto_score,
                "answers": json.dumps(answers),
            },
        )
    else:
        submission_id = await _new_submission(
            session, a, enrollment, attempts + 1, now, status, answers, auto_score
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
    if a.type == "quiz":
        await _sync_grade_item(session, a, enrollment)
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


MAX_SUBMISSION_FILES = 5


@router.post("/assessments/{assessment_id}/submissions/upload", status_code=201)
async def submit_files(
    assessment_id: UUID,
    request: Request,
    session: Session,
    files: list[UploadFile] = File(...),
    answer: str | None = Form(None, alias="text", max_length=20000),
    actor: Actor = require("submission:write_own"),
):
    """Submit an assignment with files, and optionally text. At most five files, each checked
    like a course material (app/core/scanning.py) before it is stored. Each attempt keeps its
    own files; only the student and the offering's instructors can download them."""
    a = await _assessment(session, assessment_id)
    if a.status != "published":
        raise ApiError(404, "not_found")
    if a.type != "assignment":
        raise ApiError(409, "invalid_state", "Files can be attached to assignments only.")
    enrollment = await own_enrollment(session, actor, a.section_id)
    now = datetime.now(UTC)
    await _check_open(session, a, now)
    attempts = await _finished_attempts(session, assessment_id, enrollment)
    if attempts >= a.max_attempts:
        raise ApiError(409, "already_submitted")
    if len(files) > MAX_SUBMISSION_FILES:
        raise ApiError(422, "validation_failed", f"Attach at most {MAX_SUBMISSION_FILES} files.")
    limit = get_settings().max_upload_mb * 1024 * 1024
    checked: list[tuple[str, bytes]] = []
    for upload in files:
        data = await upload.read(limit + 1)
        filename = _safe_filename(upload.filename or "file")
        scanning.check(filename, data)
        checked.append((filename, data))
    answers = {"text": answer} if answer and answer.strip() else {}
    submission_id = await _new_submission(
        session, a, enrollment, attempts + 1, now, "submitted", answers
    )
    stored = []
    for filename, data in checked:
        file_id = uuid7()
        key = storage.new_key(f"submissions/{a.section_id}/{submission_id}")
        storage.save(key, data)
        await session.execute(
            text(
                "INSERT INTO submission_files (id, submission_id, storage_key, filename, "
                "size_bytes, sha256, scan_status, created_by) VALUES (:id, :submission, :key, "
                ":filename, :size, :sha, 'clean', :by)"
            ),
            {
                "id": file_id,
                "submission": submission_id,
                "key": key,
                "filename": filename,
                "size": len(data),
                "sha": hashlib.sha256(data).hexdigest(),
                "by": actor.user_id,
            },
        )
        stored.append({"id": file_id, "filename": filename, "size_bytes": len(data)})
    late = bool(a.due_at and now > a.due_at)
    add_event(
        session,
        SUBMISSION_RECEIVED,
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
        after={"late": late, "files": len(stored)},
        request_id=request_id(request),
    )
    return {
        "id": submission_id,
        "status": "submitted",
        "submitted_at": now,
        "late": late,
        "score": None,
        "max_points": a.max_points,
        "files": stored,
    }


@router.get("/submission-files/{file_id}/download")
async def download_submission_file(file_id: UUID, session: Session, actor: Actor = require()):
    """Download a file attached to a submission: the student who submitted it and the
    offering's instructors. The lookup joins submissions and enrollments, so row-level security
    hides other students' files as well."""
    row = (
        await session.execute(
            text(
                "SELECT f.storage_key, f.filename, f.scan_status, e.student_user_id, "
                "e.section_id FROM submission_files f "
                "JOIN submissions x ON x.id = f.submission_id "
                "JOIN enrollments e ON e.id = x.enrollment_id WHERE f.id = :id"
            ),
            {"id": file_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    if row.student_user_id != actor.user_id and not await teaches(session, actor, row.section_id):
        raise ApiError(403, "forbidden")
    if row.scan_status != "clean" or not storage.exists(row.storage_key):
        raise ApiError(404, "not_found")
    return _attachment(storage.load(row.storage_key), row.filename)


def _attachment(data: bytes, filename: str, content_type: str | None = None) -> Response:
    """A download: always an attachment, with the content type from the upload allowlist."""
    if content_type is None:
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        content_type = scanning.ALLOWED.get(extension, ("application/octet-stream", None))[0]
    ascii_name = filename.encode("ascii", "ignore").decode().replace('"', "") or "file"
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/sections/{section_id}/materials")
async def materials(section_id: UUID, session: Session, actor: Actor = require()):
    instructor = await teaches(session, actor, section_id)
    if not instructor:
        await own_enrollment(session, actor, section_id)
    rows = await session.execute(
        text(
            "SELECT id, title, kind, url, body, language, published_at, filename, content_type, "
            "size_bytes FROM course_materials "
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


class BankDraw(BaseModel):
    """Build a quiz from a question bank: every matching question is copied into the quiz,
    and each attempt draws ``count`` of them at random (all of them when ``count`` is empty)."""

    bank_id: UUID
    count: int | None = Field(None, ge=1, le=200)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    tags: list[str] = Field(default_factory=list, max_length=10)


class AssessmentBody(BaseModel):
    type: Literal["assignment", "quiz"]
    title: str = Field(min_length=1, max_length=200)
    instructions: str | None = Field(None, max_length=10000)
    opens_at: datetime | None = None
    due_at: datetime
    max_points: Decimal = Field(gt=0, le=1000)
    time_limit_minutes: int | None = Field(None, ge=1, le=600)
    max_attempts: int = Field(1, ge=1, le=10)
    shuffle: bool = False
    results_release: Literal["immediate", "after_close", "manual"] = "after_close"
    publish: bool = True
    questions: list[QuestionBody] = Field(default_factory=list, max_length=200)
    from_bank: BankDraw | None = None

    @model_validator(mode="after")
    def _quiz_has_questions(self):
        if self.type == "quiz" and not self.questions and not self.from_bank:
            raise ValueError("a quiz needs questions or a question bank")
        if self.type != "quiz" and (self.questions or self.from_bank):
            raise ValueError("only quizzes have questions")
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
    questions: list[tuple[QuestionBody, UUID | None]] = [(q, None) for q in body.questions]
    draw_count = None
    if body.from_bank:
        from app.modules.teaching.banks import bank_for_section, bank_questions

        await bank_for_section(session, actor, body.from_bank.bank_id, section_id)
        pool = await bank_questions(
            session, body.from_bank.bank_id, body.from_bank.difficulty, body.from_bank.tags
        )
        if not pool:
            raise ApiError(422, "validation_failed", "No bank questions match this selection.")
        questions += pool
        if body.from_bank.count and body.from_bank.count < len(questions):
            draw_count = body.from_bank.count
    max_points = body.max_points
    if body.type == "quiz":
        total = sum((q.points for q, _ in questions), Decimal(0))
        max_points = (
            (total / len(questions) * draw_count).quantize(Decimal("0.01")) if draw_count else total
        )
    await session.execute(
        text(
            "INSERT INTO assessments (id, section_id, type, title, instructions, status, "
            "opens_at, due_at, max_points, time_limit_minutes, max_attempts, results_release, "
            "shuffle, draw_count, created_by) VALUES (:id, :s, :type, :title, :instructions, "
            ":status, :opens, :due, :max, :limit, :attempts, :release, :shuffle, :draw, :by)"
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
            "attempts": body.max_attempts,
            "release": body.results_release,
            "shuffle": body.shuffle,
            "draw": draw_count,
            "by": actor.user_id,
        },
    )
    for position, (question, source) in enumerate(questions, start=1):
        await session.execute(
            text(
                "INSERT INTO quiz_questions (id, assessment_id, type, prompt, options, "
                "correct_answer, points, position, explanation, bank_question_id) VALUES (:id, "
                ":a, :type, :prompt, CAST(:options AS jsonb), CAST(:answer AS jsonb), :points, "
                ":position, :explanation, :source)"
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
                "explanation": question.explanation,
                "source": source,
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


class AssessmentPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    instructions: str | None = Field(None, max_length=10000)
    due_at: datetime | None = None
    status: Literal["draft", "published"] | None = None


@router.patch("/assessments/{assessment_id}")
async def update_assessment(
    assessment_id: UUID,
    body: AssessmentPatch,
    request: Request,
    session: Session,
    actor: Actor = require("assessment:write_assigned"),
):
    """Edit an assessment's title, instructions or due date, or publish a draft. Publishing
    notifies the students; a published assessment with submissions cannot go back to draft."""
    a = await _assessment(session, assessment_id)
    await assigned(session, actor, a.section_id)
    if body.status == "draft" and a.status == "published":
        taken = await session.scalar(
            text("SELECT 1 FROM submissions WHERE assessment_id = :a LIMIT 1"), {"a": a.id}
        )
        if taken:
            raise ApiError(409, "invalid_state", "Students have already started this assessment.")
    due = body.due_at or a.due_at
    if a.opens_at and due and a.opens_at >= due:
        raise ApiError(422, "validation_failed", "The due date must be after the opening date.")
    await session.execute(
        text(
            "UPDATE assessments SET title = COALESCE(:title, title), "
            "instructions = COALESCE(:instructions, instructions), due_at = :due, "
            "status = COALESCE(:status, status), updated_by = :by WHERE id = :id"
        ),
        {
            "id": a.id,
            "title": body.title,
            "instructions": body.instructions,
            "due": due,
            "status": body.status,
            "by": actor.user_id,
        },
    )
    if body.status == "published" and a.status != "published":
        await _notify_section(
            session,
            a.section_id,
            "assessment.published",
            {"assessment_id": str(a.id), "title": body.title or a.title},
        )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="assessment.update",
        target_type="assessment",
        target_id=a.id,
        after=body.model_dump(mode="json", exclude_none=True),
        request_id=request_id(request),
    )
    return {"id": a.id}


@router.get("/assessments/{assessment_id}/submissions")
async def assessment_submissions(
    assessment_id: UUID, session: Session, actor: Actor = require("submission:read_assigned")
):
    a = await _assessment(session, assessment_id)
    await assigned(session, actor, a.section_id)
    rows = await session.execute(
        text(
            "SELECT x.id, x.attempt, x.status, x.submitted_at, x.deadline_at, x.auto_score, "
            "x.manual_score, x.feedback, x.graded_at, x.answers, "
            "(x.deadline_at IS NOT NULL AND x.submitted_at > x.deadline_at) AS late, "
            "u.full_name_en, u.full_name_ar, p.student_number FROM submissions x "
            "JOIN enrollments e ON e.id = x.enrollment_id JOIN users u ON u.id = e.student_user_id "
            "LEFT JOIN student_profiles p ON p.user_id = u.id WHERE x.assessment_id = :a "
            "AND x.status <> 'in_progress' ORDER BY u.full_name_en, x.attempt"
        ),
        {"a": assessment_id},
    )
    items = [dict(r._mapping) for r in rows]
    files = await _submission_files(session, [i["id"] for i in items])
    for item in items:
        item["files"] = files.get(item["id"], [])
    return {"max_points": a.max_points, "items": items}


@router.get("/submissions/{submission_id}")
async def submission_detail(
    submission_id: UUID, session: Session, actor: Actor = require("submission:read_assigned")
):
    """One submission for grading: the text, or each quiz answer with the correct answer."""
    from app.modules.teaching.quiz import score_question

    row = (
        await session.execute(
            text(
                "SELECT x.*, u.full_name_en, u.full_name_ar FROM submissions x "
                "JOIN enrollments e ON e.id = x.enrollment_id "
                "JOIN users u ON u.id = e.student_user_id WHERE x.id = :id"
            ),
            {"id": submission_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    a = await _assessment(session, row.assessment_id)
    await assigned(session, actor, a.section_id)
    data = {
        k: v
        for k, v in row._mapping.items()
        if k not in ("created_by", "updated_by", "question_ids")
    }
    data["max_points"] = a.max_points
    data["assessment_title"] = a.title
    data["assessment_type"] = a.type
    data["files"] = (await _submission_files(session, [row.id])).get(row.id, [])
    if a.type == "quiz":
        answers = row.answers or {}
        questions = (
            await session.execute(
                text(
                    "SELECT id, type, prompt, options, points, correct_answer FROM quiz_questions "
                    "WHERE assessment_id = :a ORDER BY position"
                ),
                {"a": a.id},
            )
        ).all()
        shown = set(row.question_ids or [str(q.id) for q in questions])
        data["questions"] = [
            {
                **q._mapping,
                "given": answers.get(str(q.id)),
                "earned": score_question(
                    q.type, q.correct_answer, answers.get(str(q.id)), q.points
                ),
            }
            for q in questions
            if str(q.id) in shown
        ]
    return data


class GradeBody(BaseModel):
    score: Decimal = Field(ge=0)
    feedback: str | None = Field(None, max_length=10000)


@router.put("/submissions/{submission_id}/grade")
async def grade_submission(
    submission_id: UUID,
    body: GradeBody,
    request: Request,
    session: Session,
    actor: Actor = require("submission:grade_assigned"),
):
    """Grade a submission (or override a quiz's automatic score) with written feedback. The
    student sees the score and feedback at once; the gradebook takes the best attempt."""
    row = (
        await session.execute(
            text(
                "SELECT x.id, x.assessment_id, x.enrollment_id, x.status, x.manual_score, "
                "e.student_user_id FROM submissions x JOIN enrollments e ON e.id = x.enrollment_id "
                "WHERE x.id = :id"
            ),
            {"id": submission_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    a = await _assessment(session, row.assessment_id)
    await assigned(session, actor, a.section_id)
    if row.status == "in_progress":
        raise ApiError(409, "invalid_state", "The attempt has not been submitted.")
    if body.score > a.max_points:
        raise ApiError(422, "validation_failed", f"The score cannot exceed {a.max_points}.")
    await session.execute(
        text(
            "UPDATE submissions SET manual_score = :score, feedback = :feedback, "
            "status = 'graded', graded_by = :by, graded_at = now(), updated_by = :by "
            "WHERE id = :id"
        ),
        {"id": submission_id, "score": body.score, "feedback": body.feedback, "by": actor.user_id},
    )
    await _sync_grade_item(session, a, row.enrollment_id)
    await notify(
        session,
        row.student_user_id,
        "submission.graded",
        {"assessment_id": str(a.id), "title": a.title},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="submission.grade",
        target_type="submission",
        target_id=submission_id,
        before={"score": str(row.manual_score) if row.manual_score is not None else None},
        after={"score": str(body.score)},
        request_id=request_id(request),
    )
    return {"id": submission_id, "score": body.score, "feedback": body.feedback}


async def _sync_grade_item(session, a, enrollment: UUID) -> None:
    """Copy the best attempt into the linked gradebook item, as a draft score (the instructor
    releases scores from the gradebook). Locked once final grades are approved or published."""
    item = (
        await session.execute(
            text("SELECT id, weight FROM grade_items WHERE assessment_id = :a"), {"a": a.id}
        )
    ).one_or_none()
    if item is None:
        return
    locked = await session.scalar(
        text(
            "SELECT 1 FROM final_grades WHERE enrollment_id = :e "
            "AND status IN ('approved', 'published')"
        ),
        {"e": enrollment},
    )
    if locked:
        return
    best = await session.scalar(
        text(
            "SELECT max(COALESCE(manual_score, auto_score)) FROM submissions "
            "WHERE assessment_id = :a AND enrollment_id = :e AND status <> 'in_progress'"
        ),
        {"a": a.id, "e": enrollment},
    )
    if best is None:
        return
    points = (Decimal(best) / a.max_points * item.weight).quantize(Decimal("0.01"))
    await session.execute(
        text(
            "INSERT INTO scores (id, grade_item_id, enrollment_id, score, status) "
            "VALUES (:id, :item, :e, :score, 'draft') "
            "ON CONFLICT (grade_item_id, enrollment_id) DO UPDATE SET score = EXCLUDED.score"
        ),
        {"id": uuid7(), "item": item.id, "e": enrollment, "score": points},
    )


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
    """Publish a link or text material. Files are uploaded with ``/materials/upload``."""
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


# --- File materials (uploads) ----------------------------------------------------------------


def _safe_filename(name: str) -> str:
    """The last path segment, without control characters, at most 180 characters."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return (cleaned or "file")[-180:]


@router.post("/sections/{section_id}/materials/upload", status_code=201)
async def upload_material(
    section_id: UUID,
    request: Request,
    session: Session,
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=200),
    language: Literal["en", "ar"] | None = Form(None),
    actor: Actor = require("content:write_assigned"),
):
    """Upload a file material (PDF, Office, image, video, text...). Every file is checked before
    it is stored (app/core/scanning.py); stored files are marked clean and downloadable."""
    await assigned(session, actor, section_id)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    filename = _safe_filename(file.filename or "file")
    checked = scanning.check(filename, data)
    key = storage.new_key(f"materials/{section_id}")
    storage.save(key, data)
    material_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO course_materials (id, section_id, title, kind, storage_key, language, "
            "published_at, scan_status, filename, content_type, size_bytes, sha256, created_by) "
            "VALUES (:id, :s, :title, 'file', :key, :lang, now(), 'clean', :filename, :type, "
            ":size, :sha, :by)"
        ),
        {
            "id": material_id,
            "s": section_id,
            "title": title.strip(),
            "key": key,
            "lang": language,
            "filename": filename,
            "type": checked.content_type,
            "size": len(data),
            "sha": hashlib.sha256(data).hexdigest(),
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
        action="material.upload",
        target_type="material",
        target_id=material_id,
        after={"filename": filename, "size_bytes": len(data)},
        request_id=request_id(request),
    )
    return {"id": material_id, "filename": filename, "size_bytes": len(data)}


@router.get("/materials/{material_id}/download")
async def download_material(material_id: UUID, session: Session, actor: Actor = require()):
    """Download a file material: the offering's instructors, and its enrolled students once the
    material is published. Only files that passed the checks are served, always as an
    attachment with the content type from the allowlist."""
    row = (
        await session.execute(
            text(
                "SELECT section_id, kind, storage_key, filename, content_type, published_at, "
                "scan_status FROM course_materials WHERE id = :id"
            ),
            {"id": material_id},
        )
    ).one_or_none()
    if row is None or row.kind != "file":
        raise ApiError(404, "not_found")
    if not await teaches(session, actor, row.section_id):
        await own_enrollment(session, actor, row.section_id)
        if row.published_at is None:
            raise ApiError(404, "not_found")
    if row.scan_status != "clean" or not storage.exists(row.storage_key):
        raise ApiError(404, "not_found")
    return _attachment(storage.load(row.storage_key), row.filename, row.content_type)
