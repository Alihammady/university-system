"""Question banks (ADR-026): reusable questions per course, shared by the instructors who teach
any offering of that course. Quizzes copy bank questions when they are created, so editing a
bank never changes a quiz students have already taken."""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.modules.audit.service import record
from app.modules.teaching.quiz import QuestionBody

router = APIRouter(tags=["question banks"])

TEACHES_COURSE = (
    "SELECT 1 FROM section_instructors si JOIN sections s ON s.id = si.section_id "
    "WHERE si.instructor_user_id = :u AND s.course_id = :c LIMIT 1"
)


async def _bank(session, actor: Actor, bank_id: UUID):
    bank = (
        await session.execute(
            text(
                "SELECT b.*, c.code AS course_code FROM question_banks b "
                "JOIN courses c ON c.id = b.course_id WHERE b.id = :id AND b.deleted_at IS NULL"
            ),
            {"id": bank_id},
        )
    ).one_or_none()
    if bank is None:
        raise ApiError(404, "not_found")
    if bank.owner_user_id != actor.user_id and not await session.scalar(
        text(TEACHES_COURSE), {"u": actor.user_id, "c": bank.course_id}
    ):
        raise ApiError(403, "forbidden")
    return bank


async def bank_for_section(session, actor: Actor, bank_id: UUID, section_id: UUID):
    """A bank the actor may use, for a quiz in ``section_id`` (same course)."""
    bank = await _bank(session, actor, bank_id)
    course = await session.scalar(
        text("SELECT course_id FROM sections WHERE id = :s"), {"s": section_id}
    )
    if course != bank.course_id:
        raise ApiError(422, "validation_failed", "The bank belongs to another course.")
    return bank


async def bank_questions(
    session, bank_id: UUID, difficulty: str | None, tags: list[str]
) -> list[tuple[QuestionBody, UUID]]:
    rows = await session.execute(
        text(
            "SELECT id, type, prompt, options, correct_answer, points, explanation "
            "FROM bank_questions WHERE bank_id = :b AND deleted_at IS NULL "
            "AND (CAST(:d AS text) IS NULL OR difficulty = :d) "
            "AND (cardinality(CAST(:tags AS text[])) = 0 OR tags && CAST(:tags AS text[])) "
            "ORDER BY created_at"
        ),
        {"b": bank_id, "d": difficulty, "tags": tags},
    )
    return [
        (
            QuestionBody(
                type=r.type,
                prompt=r.prompt,
                options=r.options,
                correct_answer=r.correct_answer,
                points=r.points,
                explanation=r.explanation,
            ),
            r.id,
        )
        for r in rows
    ]


@router.get("/question-banks")
async def list_banks(
    session: Session,
    course_id: UUID | None = None,
    actor: Actor = require("question_bank:write"),
):
    rows = await session.execute(
        text(
            "SELECT b.id, b.course_id, c.code AS course_code, c.title_en AS course_title_en, "
            "c.title_ar AS course_title_ar, b.title, b.description, b.owner_user_id, "
            "u.full_name_en AS owner_name_en, u.full_name_ar AS owner_name_ar, b.updated_at, "
            "(SELECT count(*) FROM bank_questions q WHERE q.bank_id = b.id "
            " AND q.deleted_at IS NULL) AS question_count "
            "FROM question_banks b JOIN courses c ON c.id = b.course_id "
            "JOIN users u ON u.id = b.owner_user_id "
            "WHERE b.deleted_at IS NULL AND (CAST(:c AS uuid) IS NULL OR b.course_id = :c) "
            "AND (b.owner_user_id = :u OR EXISTS (SELECT 1 FROM section_instructors si "
            " JOIN sections s ON s.id = si.section_id WHERE si.instructor_user_id = :u "
            " AND s.course_id = b.course_id)) ORDER BY c.code, b.title"
        ),
        {"u": actor.user_id, "c": course_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


class BankBody(BaseModel):
    course_id: UUID
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)


@router.post("/question-banks", status_code=201)
async def create_bank(
    body: BankBody,
    request: Request,
    session: Session,
    actor: Actor = require("question_bank:write"),
):
    if not await session.scalar(text(TEACHES_COURSE), {"u": actor.user_id, "c": body.course_id}):
        raise ApiError(403, "forbidden", "You can create banks only for courses you teach.")
    bank_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO question_banks (id, course_id, owner_user_id, title, description, "
            "created_by) VALUES (:id, :c, :u, :t, :d, :u)"
        ),
        {
            "id": bank_id,
            "c": body.course_id,
            "u": actor.user_id,
            "t": body.title,
            "d": body.description,
        },
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="question_bank.create",
        target_type="question_bank",
        target_id=bank_id,
        after={"title": body.title},
        request_id=request_id(request),
    )
    return {"id": bank_id}


@router.get("/question-banks/{bank_id}")
async def get_bank(bank_id: UUID, session: Session, actor: Actor = require("question_bank:write")):
    bank = await _bank(session, actor, bank_id)
    rows = await session.execute(
        text(
            "SELECT id, type, prompt, options, correct_answer, points, explanation, difficulty, "
            "tags, updated_at FROM bank_questions WHERE bank_id = :b AND deleted_at IS NULL "
            "ORDER BY created_at"
        ),
        {"b": bank_id},
    )
    data = {k: v for k, v in bank._mapping.items() if k not in ("created_by", "updated_by")}
    data["questions"] = [dict(r._mapping) for r in rows]
    return data


class BankQuestionBody(QuestionBody):
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    tags: list[str] = Field(default_factory=list, max_length=10)


class ImportBody(BaseModel):
    questions: list[BankQuestionBody] = Field(min_length=1, max_length=200)


async def _insert(session, bank_id: UUID, q: BankQuestionBody, by: UUID) -> UUID:
    question_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO bank_questions (id, bank_id, type, prompt, options, correct_answer, "
            "points, explanation, difficulty, tags, created_by) VALUES (:id, :b, :type, :prompt, "
            "CAST(:options AS jsonb), CAST(:answer AS jsonb), :points, :explanation, :difficulty, "
            "CAST(:tags AS text[]), :by)"
        ),
        {
            "id": question_id,
            "b": bank_id,
            "type": q.type,
            "prompt": q.prompt,
            "options": json.dumps(q.options) if q.options else None,
            "answer": json.dumps(q.correct_answer),
            "points": q.points,
            "explanation": q.explanation,
            "difficulty": q.difficulty,
            "tags": [t.strip().lower() for t in q.tags if t.strip()],
            "by": by,
        },
    )
    return question_id


@router.post("/question-banks/{bank_id}/questions", status_code=201)
async def add_questions(
    bank_id: UUID,
    body: ImportBody,
    session: Session,
    actor: Actor = require("question_bank:write"),
):
    """Add one or many questions (bulk import)."""
    await _bank(session, actor, bank_id)
    ids = [await _insert(session, bank_id, q, actor.user_id) for q in body.questions]
    await session.execute(
        text("UPDATE question_banks SET updated_at = now() WHERE id = :id"), {"id": bank_id}
    )
    return {"ids": ids}


async def _question(session, actor: Actor, question_id: UUID):
    row = (
        await session.execute(
            text("SELECT bank_id FROM bank_questions WHERE id = :id AND deleted_at IS NULL"),
            {"id": question_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    await _bank(session, actor, row.bank_id)
    return row


@router.put("/bank-questions/{question_id}")
async def update_question(
    question_id: UUID,
    body: BankQuestionBody,
    session: Session,
    actor: Actor = require("question_bank:write"),
):
    await _question(session, actor, question_id)
    await session.execute(
        text(
            "UPDATE bank_questions SET type = :type, prompt = :prompt, "
            "options = CAST(:options AS jsonb), correct_answer = CAST(:answer AS jsonb), "
            "points = :points, explanation = :explanation, difficulty = :difficulty, "
            "tags = CAST(:tags AS text[]), updated_by = :by WHERE id = :id"
        ),
        {
            "id": question_id,
            "type": body.type,
            "prompt": body.prompt,
            "options": json.dumps(body.options) if body.options else None,
            "answer": json.dumps(body.correct_answer),
            "points": body.points,
            "explanation": body.explanation,
            "difficulty": body.difficulty,
            "tags": [t.strip().lower() for t in body.tags if t.strip()],
            "by": actor.user_id,
        },
    )
    return {"id": question_id}


@router.delete("/bank-questions/{question_id}", status_code=204)
async def delete_question(
    question_id: UUID, session: Session, actor: Actor = require("question_bank:write")
):
    await _question(session, actor, question_id)
    await session.execute(
        text("UPDATE bank_questions SET deleted_at = now(), updated_by = :by WHERE id = :id"),
        {"id": question_id, "by": actor.user_id},
    )
