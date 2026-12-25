"""Registration and teaching tables (Phase 3 PR 4): constraints, search, scan status, seats and
the worker's limits (task §10 items 3, 4, 12, 15, 17, 19)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7
from app.core.search import EMBEDDING_DIM
from app.modules import load_all_models
from app.modules.teaching.models import CourseMaterial
from tests.conftest import assert_violates
from tests.db.test_academics_scheduling import Catalog, insert_catalog
from tests.db.test_identity import insert_user

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"
SHA = "a" * 64
# Every file material records its file (migration 0014, ck_course_materials_file_details).
FILE_DETAILS = {
    "filename": "notes.pdf",
    "content_type": "application/pdf",
    "size_bytes": 1,
    "sha256": SHA,
}
NOW = datetime(2027, 10, 1, 9, 0, tzinfo=UTC)


async def enroll(connection, section_id: UUID, student_id: UUID) -> UUID:
    enrollment_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO enrollments (id, student_user_id, section_id) "
            "VALUES (:id, :student, :section)"
        ),
        {"id": enrollment_id, "student": student_id, "section": section_id},
    )
    return enrollment_id


async def insert_assessment(connection, section_id: UUID, type_: str = "quiz") -> UUID:
    assessment_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO assessments (id, section_id, type, title, max_points, time_limit_minutes) "
            "VALUES (:id, :section, :type, 'Quiz 1', 10, 20)"
        ),
        {"id": assessment_id, "section": section_id, "type": type_},
    )
    return assessment_id


async def insert_submission(connection, assessment_id: UUID, enrollment_id: UUID) -> UUID:
    submission_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO submissions (id, assessment_id, enrollment_id, started_at, deadline_at) "
            "VALUES (:id, :assessment, :enrollment, :started, :deadline)"
        ),
        {
            "id": submission_id,
            "assessment": assessment_id,
            "enrollment": enrollment_id,
            "started": NOW,
            "deadline": NOW + timedelta(minutes=20),
        },
    )
    return submission_id


# --- registration ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enrollment_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    student = await insert_user(migrator_tx, "student@example.edu")
    await enroll(migrator_tx, catalog.section_id, student)
    insert = (
        "INSERT INTO enrollments (id, student_user_id, section_id, status, source) "
        "VALUES (:id, :student, :section, :status, :source)"
    )
    valid = {"student": student, "section": catalog.section_id, "status": "enrolled"}
    await assert_violates(
        migrator_tx, insert, {"id": uuid7(), **valid, "source": "self"}, match=UNIQUE
    )
    other = await insert_user(migrator_tx, "other@example.edu")
    for change in ({"status": "pending", "source": "self"}, {"source": "agent"}):
        await assert_violates(
            migrator_tx,
            insert,
            {"id": uuid7(), **valid, "student": other, "source": "self", **change},
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_waitlist_partial_uniques(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    first, second = (
        await insert_user(migrator_tx, "first@example.edu"),
        await insert_user(migrator_tx, "second@example.edu"),
    )
    insert = (
        "INSERT INTO waitlist_entries (id, section_id, student_user_id, position, status) "
        "VALUES (:id, :section, :student, :position, :status)"
    )
    section = catalog.section_id
    await migrator_tx.execute(
        text(insert),
        {"id": uuid7(), "section": section, "student": first, "position": 1, "status": "active"},
    )
    # Same student active twice; same active position twice.
    for student, position in ((first, 2), (second, 1)):
        await assert_violates(
            migrator_tx,
            insert,
            {
                "id": uuid7(),
                "section": section,
                "student": student,
                "position": position,
                "status": "active",
            },
            match=UNIQUE,
        )
    # Inactive entries do not hold a place: history may repeat student and position.
    for status in ("cancelled", "promoted"):
        await migrator_tx.execute(
            text(insert),
            {"id": uuid7(), "section": section, "student": first, "position": 1, "status": status},
        )
    for change in ({"position": 0}, {"status": "waiting"}):
        await assert_violates(
            migrator_tx,
            insert,
            {
                "id": uuid7(),
                "section": section,
                "student": second,
                "position": 5,
                "status": "active",
                **change,
            },
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_registration_hold_rules(migrator_tx) -> None:
    student = await insert_user(migrator_tx, "student@example.edu")
    insert = (
        "INSERT INTO registration_holds (id, student_user_id, type, reason) "
        "VALUES (:id, :student, :type, :reason)"
    )
    await migrator_tx.execute(
        text(insert),
        {"id": uuid7(), "student": student, "type": "financial", "reason": "Unpaid fees"},
    )
    for change in ({"type": "Financial Hold"}, {"reason": ""}):
        await assert_violates(
            migrator_tx,
            insert,
            {"id": uuid7(), "student": student, "type": "financial", "reason": "x", **change},
            match=CHECK,
        )


# --- materials, search and scan status -----------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "columns", "scan_status"),
    [
        # task §10 item 19: a file needs a scan status
        ("file", {"storage_key": "k", **FILE_DETAILS}, None),
        ("file", {"storage_key": "k", **FILE_DETAILS}, "quarantined"),
        ("file", FILE_DETAILS, "scan_pending"),  # a file needs a storage key
        ("file", {"storage_key": "k"}, "scan_pending"),  # and its name, type, size and checksum
        ("link", {"url": "https://example.edu"}, "clean"),  # links have no scan status
        ("text", {"body": "Week 1 notes"}, "scan_pending"),
        ("link", {}, None),
        ("video", {"url": "https://example.edu"}, None),
    ],
)
async def test_course_material_kind_and_scan_status(
    migrator_tx, kind: str, columns: dict, scan_status: str | None
) -> None:
    catalog = await insert_catalog(migrator_tx)
    names = ", ".join(columns)
    values = ", ".join(f":{name}" for name in columns)
    await assert_violates(
        migrator_tx,
        "INSERT INTO course_materials (id, section_id, title, kind, scan_status"
        f"{', ' + names if names else ''}) VALUES (:id, :section, 'Notes', :kind, :scan_status"
        f"{', ' + values if values else ''})",
        {
            "id": uuid7(),
            "section": catalog.section_id,
            "kind": kind,
            "scan_status": scan_status,
            **columns,
        },
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_orm_defaults_scan_status_by_kind(migrator_tx) -> None:
    load_all_models()  # resolve FK targets such as users.id for the ORM flush
    catalog = await insert_catalog(migrator_tx)
    session = AsyncSession(bind=migrator_tx, join_transaction_mode="create_savepoint")
    file = CourseMaterial(
        section_id=catalog.section_id,
        title="Slides",
        kind="file",
        storage_key="m/1.pdf",
        **FILE_DETAILS,
    )
    link = CourseMaterial(section_id=catalog.section_id, title="Site", kind="link", url="https://x")
    session.add_all([file, link])
    await session.flush()
    assert file.scan_status == "scan_pending"
    assert link.scan_status is None


@pytest.mark.asyncio
async def test_chunk_indexes_exist(migrator_tx) -> None:
    rows = (
        await migrator_tx.execute(
            text("SELECT indexdef FROM pg_indexes WHERE tablename = 'material_chunks'")
        )
    ).scalars()
    definitions = " ".join(rows)
    assert "USING hnsw (embedding vector_cosine_ops)" in definitions
    assert "USING gin (content_tsv)" in definitions


def unit_vector(axis: int) -> str:
    values = [0.0] * EMBEDDING_DIM
    values[axis] = 1.0
    return "[" + ",".join(str(v) for v in values) + "]"


@pytest.mark.asyncio
async def test_vector_and_keyword_search(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    material_id = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO course_materials (id, section_id, title, kind, body) "
            "VALUES (:id, :section, 'Notes', 'text', 'body')"
        ),
        {"id": material_id, "section": catalog.section_id},
    )
    chunks = (
        (0, "en", "Binary search trees keep keys in order.", unit_vector(0)),
        (1, "ar", "الأشجار الثنائية تحفظ المفاتيح مرتبة.", unit_vector(1)),
        (2, "en", "Hash tables give constant time lookups.", None),
    )
    for index, language, content, embedding in chunks:
        await migrator_tx.execute(
            text(
                "INSERT INTO material_chunks (id, material_id, chunk_index, language, content, "
                "embedding) VALUES (:id, :material, :index, :language, :content, "
                "CAST(:embedding AS vector))"
            ),
            {
                "id": uuid7(),
                "material": material_id,
                "index": index,
                "language": language,
                "content": content,
                "embedding": embedding,
            },
        )
    # Nearest neighbour by cosine distance; chunks without embeddings are skipped.
    query = [0.0] * EMBEDDING_DIM
    query[1], query[0] = 0.9, 0.1
    nearest = await migrator_tx.scalar(
        text(
            "SELECT chunk_index FROM material_chunks WHERE embedding IS NOT NULL "
            "ORDER BY embedding <=> CAST(:query AS vector) LIMIT 1"
        ),
        {"query": "[" + ",".join(str(v) for v in query) + "]"},
    )
    assert nearest == 1
    keyword = text(
        "SELECT chunk_index FROM material_chunks "
        "WHERE content_tsv @@ plainto_tsquery('simple', :q) ORDER BY chunk_index"
    )
    assert (await migrator_tx.execute(keyword, {"q": "المفاتيح"})).scalars().all() == [1]
    assert (await migrator_tx.execute(keyword, {"q": "hash"})).scalars().all() == [2]
    await assert_violates(
        migrator_tx,
        "INSERT INTO material_chunks (id, material_id, chunk_index, language, content) "
        "VALUES (:id, :material, 0, 'en', 'duplicate index')",
        {"id": uuid7(), "material": material_id},
        match=UNIQUE,
    )
    await assert_violates(
        migrator_tx,
        "INSERT INTO material_chunks (id, material_id, chunk_index, language, content) "
        "VALUES (:id, :material, 9, 'fr', 'langue')",
        {"id": uuid7(), "material": material_id},
        match=CHECK,
    )


# --- announcements, assessments, quizzes ----------------------------------------------------


@pytest.mark.asyncio
async def test_announcement_rules(migrator_tx) -> None:
    insert = (
        "INSERT INTO announcements (id, title_en, title_ar, body_en, status, published_at) "
        "VALUES (:id, :title_en, :title_ar, 'Body', :status, :published_at)"
    )
    valid = {"title_en": "Exam", "title_ar": None, "status": "draft", "published_at": None}
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})  # university-wide draft
    await migrator_tx.execute(
        text(insert),
        {**valid, "id": uuid7(), "title_en": None, "title_ar": "امتحان"},
    )
    for change in (
        {"status": "published"},  # published needs published_at
        {"published_at": NOW},  # a draft has no published_at
        {"title_en": None},
        {"status": "archived"},
    ):
        await assert_violates(migrator_tx, insert, {**valid, "id": uuid7(), **change}, match=CHECK)


@pytest.mark.asyncio
async def test_assessment_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    assessment_id = await insert_assessment(migrator_tx, catalog.section_id)
    row = (
        await migrator_tx.execute(
            text(
                "SELECT status, results_release, max_attempts, shuffle FROM assessments "
                "WHERE id = :id"
            ),
            {"id": assessment_id},
        )
    ).one()
    assert tuple(row) == ("draft", "after_close", 1, False)
    for assignment, params in (
        ("opens_at = :t, due_at = :t", {"t": NOW}),
        ("type = 'essay'", {}),
        ("results_release = 'never'", {}),
        ("status = 'graded'", {}),
        ("max_points = 0", {}),
        ("max_attempts = 0", {}),
        ("time_limit_minutes = 0", {}),
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE assessments SET {assignment} WHERE id = :id",
            {"id": assessment_id, **params},
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_quiz_question_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    assessment_id = await insert_assessment(migrator_tx, catalog.section_id)
    insert = (
        "INSERT INTO quiz_questions (id, assessment_id, type, prompt, options, correct_answer, "
        "points, position) VALUES (:id, :assessment, :type, 'Q?', CAST(:options AS jsonb), "
        "'0'::jsonb, 1, :position)"
    )
    valid = {"assessment": assessment_id, "type": "mcq", "options": '["a", "b"]', "position": 1}
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **valid}, match=UNIQUE)
    await migrator_tx.execute(
        text(insert), {**valid, "id": uuid7(), "type": "true_false", "options": None, "position": 2}
    )
    for change in ({"options": '["only"]'}, {"options": None}, {"type": "essay"}):
        await assert_violates(
            migrator_tx, insert, {**valid, "id": uuid7(), "position": 3, **change}, match=CHECK
        )


# --- submissions and attendance -------------------------------------------------------------


@pytest.mark.asyncio
async def test_submission_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    enrollment = await enroll(migrator_tx, catalog.section_id, await insert_user(migrator_tx))
    assessment = await insert_assessment(migrator_tx, catalog.section_id)
    submission = await insert_submission(migrator_tx, assessment, enrollment)
    await assert_violates(
        migrator_tx,
        "INSERT INTO submissions (id, assessment_id, enrollment_id, started_at) "
        "VALUES (:id, :assessment, :enrollment, now())",
        {"id": uuid7(), "assessment": assessment, "enrollment": enrollment},
        match=UNIQUE,
    )
    for assignment, params in (
        ("status = 'submitted'", {}),  # submitted needs submitted_at
        ("submitted_at = :t", {"t": NOW + timedelta(minutes=5)}),  # in_progress has none
        ("deadline_at = started_at", {}),
        ("attempt = 0", {}),
        ("auto_score = -1", {}),
        ("status = 'late'", {}),
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE submissions SET {assignment} WHERE id = :id",
            {"id": submission, **params},
            match=CHECK,
        )
    await migrator_tx.execute(
        text("UPDATE submissions SET status = 'submitted', submitted_at = :t WHERE id = :id"),
        {"id": submission, "t": NOW + timedelta(minutes=5)},
    )
    insert_file = (
        "INSERT INTO submission_files (id, submission_id, storage_key, filename, size_bytes, "
        "sha256) VALUES (:id, :submission, :key, 'a.pdf', 10, :sha)"
    )
    file_id = uuid7()
    await migrator_tx.execute(
        text(insert_file), {"id": file_id, "submission": submission, "key": "s/1", "sha": SHA}
    )
    assert (
        await migrator_tx.scalar(
            text("SELECT scan_status FROM submission_files WHERE id = :id"), {"id": file_id}
        )
        == "scan_pending"
    )
    await assert_violates(
        migrator_tx,
        insert_file,
        {"id": uuid7(), "submission": submission, "key": "s/2", "sha": "XYZ"},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        "UPDATE submission_files SET scan_status = 'unknown' WHERE id = :id",
        {"id": file_id},
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_attendance_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    enrollment = await enroll(migrator_tx, catalog.section_id, await insert_user(migrator_tx))
    session_insert = (
        "INSERT INTO attendance_sessions (id, section_id, meeting_date) "
        "VALUES (:id, :section, :day)"
    )
    session_id = uuid7()
    day = {"section": catalog.section_id, "day": date(2027, 10, 4)}
    await migrator_tx.execute(text(session_insert), {"id": session_id, **day})
    # NULLS NOT DISTINCT: a second extra session on the same day is a duplicate.
    await assert_violates(migrator_tx, session_insert, {"id": uuid7(), **day}, match=UNIQUE)
    record = (
        "INSERT INTO attendance_records (id, attendance_session_id, enrollment_id, status) "
        "VALUES (:id, :session, :enrollment, :status)"
    )
    valid = {"session": session_id, "enrollment": enrollment, "status": "present"}
    await migrator_tx.execute(text(record), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, record, {"id": uuid7(), **valid}, match=UNIQUE)
    await assert_violates(
        migrator_tx, record, {**valid, "id": uuid7(), "status": "sick"}, match=CHECK
    )


# --- committed data for role tests ---------------------------------------------------------


@dataclass(frozen=True)
class Committed:
    catalog: Catalog
    students: tuple[UUID, UUID]
    enrollment_id: UUID
    material_id: UUID
    file_id: UUID


@pytest.fixture
async def committed(role_engines) -> AsyncIterator[Committed]:
    """Rows committed as app_migrator (other roles must see them), removed afterwards."""
    engine = role_engines["app_migrator"]
    async with engine.begin() as connection:
        catalog = await insert_catalog(connection, suffix="R")
        await connection.execute(
            text("UPDATE sections SET capacity = 2 WHERE id = :id"), {"id": catalog.section_id}
        )
        students = (
            await insert_user(connection, "seat-a@example.edu"),
            await insert_user(connection, "seat-b@example.edu"),
        )
        third = await insert_user(connection, "seat-c@example.edu")
        enrollment_id = await enroll(connection, catalog.section_id, third)
        await connection.execute(
            text("UPDATE sections SET enrolled_count = 1 WHERE id = :id"),
            {"id": catalog.section_id},
        )
        material_id = uuid7()
        await connection.execute(
            text(
                "INSERT INTO course_materials (id, section_id, title, kind, storage_key, "
                "scan_status, filename, content_type, size_bytes, sha256) VALUES (:id, :section, "
                "'Slides', 'file', 'm/r.pdf', 'scan_pending', :filename, :content_type, "
                ":size_bytes, :sha256)"
            ),
            {"id": material_id, "section": catalog.section_id, **FILE_DETAILS},
        )
        assessment = await insert_assessment(connection, catalog.section_id, "assignment")
        submission = await insert_submission(connection, assessment, enrollment_id)
        file_id = uuid7()
        await connection.execute(
            text(
                "INSERT INTO submission_files (id, submission_id, storage_key, filename, "
                "size_bytes, sha256) VALUES (:id, :submission, 's/r', 'r.pdf', 1, :sha)"
            ),
            {"id": file_id, "submission": submission, "sha": SHA},
        )
    try:
        yield Committed(catalog, students, enrollment_id, material_id, file_id)
    finally:
        async with engine.begin() as connection:
            section = {"section": catalog.section_id}
            for statement in (
                "DELETE FROM submission_files WHERE submission_id IN (SELECT s.id FROM "
                "submissions s JOIN assessments a ON a.id = s.assessment_id "
                "WHERE a.section_id = :section)",
                "DELETE FROM submissions WHERE assessment_id IN "
                "(SELECT id FROM assessments WHERE section_id = :section)",
                "DELETE FROM assessments WHERE section_id = :section",
                "DELETE FROM course_materials WHERE section_id = :section",
                "DELETE FROM waitlist_entries WHERE section_id = :section",
                "DELETE FROM enrollments WHERE section_id = :section",
                "DELETE FROM sections WHERE id = :section",
            ):
                await connection.execute(text(statement), section)
            await connection.execute(
                text("DELETE FROM courses WHERE department_id = :d"),
                {"d": catalog.department_id},
            )
            await connection.execute(
                text("DELETE FROM semesters WHERE id = :s"), {"s": catalog.semester_id}
            )
            await connection.execute(
                text("DELETE FROM departments WHERE id = :d"), {"d": catalog.department_id}
            )
            await connection.execute(text("DELETE FROM users WHERE email LIKE 'seat-%'"))


# --- seat capacity under concurrency (task §10 item 4) -------------------------------------


async def try_take_seat(engine, section_id: UUID, student_id: UUID) -> bool:
    """The Phase 7 pattern: lock the section row, check, insert, increment, commit."""
    async with engine.begin() as connection:
        row = (
            await connection.execute(
                text("SELECT capacity, enrolled_count FROM sections WHERE id = :id FOR UPDATE"),
                {"id": section_id},
            )
        ).one()
        await asyncio.sleep(0.3)  # widen the race window while holding the lock
        if row.enrolled_count >= row.capacity:
            return False
        await enroll(connection, section_id, student_id)
        await connection.execute(
            text("UPDATE sections SET enrolled_count = enrolled_count + 1 WHERE id = :id"),
            {"id": section_id},
        )
        return True


@pytest.mark.asyncio
async def test_last_seat_goes_to_exactly_one_student(role_engines, committed) -> None:
    section_id = committed.catalog.section_id
    results = await asyncio.gather(
        *(try_take_seat(role_engines["app_api"], section_id, s) for s in committed.students)
    )
    assert sorted(results) == [False, True]
    # Count as the owner: enrollments are behind RLS, and this check is about the seat rule.
    async with role_engines["app_migrator"].connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT s.capacity, s.enrolled_count, "
                    "(SELECT count(*) FROM enrollments e WHERE e.section_id = s.id) AS rows "
                    "FROM sections s WHERE s.id = :id"
                ),
                {"id": section_id},
            )
        ).one()
    assert row.enrolled_count == row.capacity == row.rows == 2


# --- worker limits (ADR-024; task §10 items 17 and 19) -------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("table", ["course_materials", "submission_files"])
async def test_worker_updates_scan_status_only(role_engines, committed, table: str) -> None:
    row_id = committed.material_id if table == "course_materials" else committed.file_id
    async with role_engines["app_worker"].connect() as connection:
        await connection.execute(
            text(f"UPDATE {table} SET scan_status = 'clean' WHERE id = :id"), {"id": row_id}
        )
        assert (
            await connection.scalar(
                text(f"SELECT scan_status FROM {table} WHERE id = :id"), {"id": row_id}
            )
            == "clean"
        )
        await connection.rollback()
        with pytest.raises(DBAPIError, match=CHECK):
            await connection.execute(
                text(f"UPDATE {table} SET scan_status = 'unknown' WHERE id = :id"),
                {"id": row_id},
            )
        await connection.rollback()
        other_column = "title = 'x'" if table == "course_materials" else "filename = 'x'"
        for assignment in ("storage_key = 'evil'", other_column):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(
                    text(f"UPDATE {table} SET {assignment} WHERE id = :id"), {"id": row_id}
                )
            await connection.rollback()
        for statement in (f"DELETE FROM {table}", f"INSERT INTO {table} (id) VALUES (:id)"):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement), {"id": uuid7()})
            await connection.rollback()


@pytest.mark.asyncio
async def test_worker_cannot_write_registration_or_read_answers(role_engines, committed) -> None:
    params = {"id": committed.enrollment_id}
    statements = [
        f"{verb} {table}"
        for table in ("enrollments", "waitlist_entries", "sections", "registration_holds")
        for verb in ("DELETE FROM",)
    ] + [
        "INSERT INTO enrollments (id) VALUES (:id)",
        "INSERT INTO waitlist_entries (id) VALUES (:id)",
        "INSERT INTO registration_holds (id) VALUES (:id)",
        "UPDATE enrollments SET status = 'dropped' WHERE id = :id",
        "UPDATE waitlist_entries SET status = 'promoted' WHERE id = :id",
        "UPDATE registration_holds SET released_at = now() WHERE id = :id",
        "UPDATE sections SET enrolled_count = 0 WHERE id = :id",
        "SELECT * FROM waitlist_entries",
        "SELECT * FROM registration_holds",
        "SELECT * FROM quiz_questions",
        "SELECT * FROM submissions",
        "SELECT * FROM attendance_records",
        "SELECT * FROM material_chunks",
    ]
    async with role_engines["app_worker"].connect() as connection:
        # RLS (PR 9): the worker reads enrollments only as a system actor.
        await connection.execute(text("SELECT set_config('app.actor_kind', 'system', true)"))
        assert await connection.scalar(text("SELECT count(*) FROM enrollments")) >= 1
        await connection.rollback()
        for statement in statements:
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement), params)
            await connection.rollback()


@pytest.mark.asyncio
async def test_readonly_cannot_read_quiz_or_submission_answers(engine_for) -> None:
    async with engine_for("app_readonly").connect() as connection:
        await connection.execute(text("SELECT id, prompt, options FROM quiz_questions"))
        await connection.execute(text("SELECT id, status, auto_score FROM submissions"))
        for statement in (
            "SELECT correct_answer FROM quiz_questions",
            "SELECT * FROM quiz_questions",
            "SELECT answers FROM submissions",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_api_cannot_delete_academic_records(role_engines) -> None:
    async with role_engines["app_api"].connect() as connection:
        for table in (
            "enrollments",
            "waitlist_entries",
            "registration_holds",
            "assessments",
            "submissions",
            "submission_files",
            "attendance_sessions",
            "attendance_records",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"DELETE FROM {table}"))
            await connection.rollback()
