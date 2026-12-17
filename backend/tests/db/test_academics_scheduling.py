"""Academics and scheduling tables (Phase 3 PR 3): constraints, settings seed, grants, helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7
from app.modules.academics.defaults import (
    ACADEMIC_SETTINGS,
    DEFAULT_GRADE_SCALE,
    DEFAULT_GRADE_SCALE_ENTRIES,
)
from tests.conftest import assert_violates
from tests.db.test_identity import insert_user, role_id

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"
FOREIGN_KEY = "violates foreign key constraint"


@dataclass(frozen=True)
class Catalog:
    department_id: UUID
    course_id: UUID
    other_course_id: UUID
    semester_id: UUID
    section_id: UUID


async def insert_catalog(connection, suffix: str = "") -> Catalog:
    """One department, two courses, a semester and an open section with 30 seats."""
    ids = {name: uuid7() for name in ("dept", "course", "other", "semester", "section")}
    statements = (
        (
            "INSERT INTO departments (id, code, name_en, name_ar) "
            "VALUES (:dept, :dept_code, 'Computer Science', 'علوم الحاسوب')"
        ),
        (
            "INSERT INTO courses (id, department_id, code, title_en, credits) "
            "VALUES (:course, :dept, :course_code, 'Data Structures', 3), "
            "(:other, :dept, :other_code, 'Programming I', 3)"
        ),
        (
            "INSERT INTO semesters (id, code, term, name_en, starts_on, ends_on) "
            "VALUES (:semester, :semester_code, 'FA', 'Fall', '2027-09-01', '2027-12-20')"
        ),
        (
            "INSERT INTO sections (id, course_id, semester_id, section_code, capacity, status) "
            "VALUES (:section, :course, :semester, '01', 30, 'open')"
        ),
    )
    params = {
        **ids,
        "dept_code": f"CS{suffix}",
        "course_code": f"CS201{suffix}",
        "other_code": f"CS101{suffix}",
        "semester_code": f"{2027 + len(suffix)}-FA",
    }
    for statement in statements:
        await connection.execute(text(statement), params)
    return Catalog(ids["dept"], ids["course"], ids["other"], ids["semester"], ids["section"])


# --- academic structure -------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "term"),
    [("2027-WI", "FA"), ("27-FA", "FA"), ("2027-fa", "FA"), ("2027-FA", "SP"), ("2027-XX", "XX")],
)
async def test_semester_code_and_term_rules(migrator_tx, code: str, term: str) -> None:
    await assert_violates(
        migrator_tx,
        "INSERT INTO semesters (id, code, term, name_en, starts_on, ends_on) "
        "VALUES (:id, :code, :term, 'Term', '2027-09-01', '2027-12-20')",
        {"id": uuid7(), "code": code, "term": term},
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_semester_dates_status_and_unique_code(migrator_tx) -> None:
    insert = (
        "INSERT INTO semesters (id, code, term, name_en, starts_on, ends_on, status) "
        "VALUES (:id, :code, :term, 'Term', CAST(:starts AS date), CAST(:ends AS date), :status)"
    )
    valid = {
        "code": "2028-SU",
        "term": "SU",
        "starts": date(2028, 6, 1),
        "ends": date(2028, 8, 1),
        "status": "planned",
    }
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **valid}, match=UNIQUE)
    for change in ({"ends": date(2028, 6, 1)}, {"status": "archived"}):
        await assert_violates(
            migrator_tx, insert, {**valid, "id": uuid7(), "code": "2029-SU", **change}, match=CHECK
        )


@pytest.mark.asyncio
async def test_course_prerequisite_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    insert = (
        "INSERT INTO course_prerequisites (id, course_id, prerequisite_course_id, min_grade) "
        "VALUES (:id, :course, :prerequisite, 'C')"
    )
    pair = {"course": catalog.course_id, "prerequisite": catalog.other_course_id}
    await migrator_tx.execute(text(insert), {"id": uuid7(), **pair})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **pair}, match=UNIQUE)
    await assert_violates(
        migrator_tx,
        insert,
        {"id": uuid7(), "course": catalog.course_id, "prerequisite": catalog.course_id},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        insert,
        {"id": uuid7(), "course": catalog.course_id, "prerequisite": uuid7()},
        match=FOREIGN_KEY,
    )


@pytest.mark.asyncio
async def test_department_program_and_course_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    await assert_violates(
        migrator_tx,
        "INSERT INTO departments (id, code, name_en) VALUES (:id, 'CS', 'Duplicate')",
        {"id": uuid7()},
        match=UNIQUE,
    )
    await assert_violates(
        migrator_tx,
        "INSERT INTO courses (id, department_id, code, title_en, credits) "
        "VALUES (:id, :dept, 'CS301', 'Negative', -1)",
        {"id": uuid7(), "dept": catalog.department_id},
        match=CHECK,
    )
    program = (
        "INSERT INTO programs (id, department_id, code, name_en, degree_level, total_credits, "
        "min_credits_per_term, max_credits_per_term) "
        "VALUES (:id, :dept, :code, 'BSc Computer Science', :level, 120, :min, :max)"
    )
    valid = {"dept": catalog.department_id, "code": "BSC-CS", "level": "bachelor"}
    await migrator_tx.execute(text(program), {"id": uuid7(), **valid, "min": None, "max": None})
    for change in (
        {"code": "BSC-X", "min": 19, "max": 18},  # Q-04 limits must be ordered
        {"code": "BSC-Y", "level": "associate", "min": None, "max": None},
        {"code": "BSC-Z", "min": None, "max": 0},
    ):
        await assert_violates(migrator_tx, program, {"id": uuid7(), **valid, **change}, match=CHECK)


@pytest.mark.asyncio
async def test_calendar_events_and_registration_windows(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    event = (
        "INSERT INTO academic_calendar_events (id, semester_id, type, event_date) "
        "VALUES (:id, :semester, :type, '2027-09-15')"
    )
    await migrator_tx.execute(
        text(event), {"id": uuid7(), "semester": catalog.semester_id, "type": "add_drop_end"}
    )
    await assert_violates(
        migrator_tx,
        event,
        {"id": uuid7(), "semester": catalog.semester_id, "type": "add_drop_end"},
        match=UNIQUE,
    )
    await assert_violates(
        migrator_tx,
        event,
        {"id": uuid7(), "semester": catalog.semester_id, "type": "party"},
        match=CHECK,
    )
    window = (
        "INSERT INTO registration_windows (id, semester_id, opens_at, closes_at, audience) "
        "VALUES (:id, :semester, CAST(:opens AS timestamptz), CAST(:closes AS timestamptz), "
        "CAST(:audience AS jsonb))"
    )
    valid = {
        "semester": catalog.semester_id,
        "opens": datetime.fromisoformat("2027-08-01T08:00:00+03:00"),
        "closes": datetime.fromisoformat("2027-08-10T23:59:00+03:00"),
        "audience": "{}",
    }
    await migrator_tx.execute(text(window), {"id": uuid7(), **valid})
    for change in ({"closes": valid["opens"]}, {"audience": "[]"}):
        await assert_violates(migrator_tx, window, {**valid, "id": uuid7(), **change}, match=CHECK)


@pytest.mark.asyncio
async def test_grade_scale_entry_rules(migrator_tx) -> None:
    scale_id = uuid7()
    await migrator_tx.execute(
        text("INSERT INTO grade_scales (id, name) VALUES (:id, 'test_scale')"), {"id": scale_id}
    )
    insert = (
        "INSERT INTO grade_scale_entries "
        "(id, grade_scale_id, letter, min_score, grade_points, counts_in_gpa) "
        "VALUES (:id, :scale, :letter, :min_score, :points, :counts)"
    )
    valid = {"scale": scale_id, "letter": "A", "min_score": 90, "points": 4, "counts": True}
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **valid}, match=UNIQUE)
    # A letter outside the GPA needs no score; one inside it needs both.
    await migrator_tx.execute(
        text(insert),
        {"id": uuid7(), **valid, "letter": "W", "min_score": None, "points": None, "counts": False},
    )
    for change in (
        {"letter": "B", "min_score": None},
        {"letter": "C", "points": None},
        {"letter": "D", "min_score": 101},
        {"letter": "E", "points": -1},
        {"letter": "pass"},
    ):
        await assert_violates(migrator_tx, insert, {**valid, "id": uuid7(), **change}, match=CHECK)


@pytest.mark.asyncio
async def test_academic_settings_key_format(migrator_tx) -> None:
    insert = "INSERT INTO academic_settings (key, value) VALUES (:key, '1'::jsonb)"
    await migrator_tx.execute(text(insert), {"key": "test.some_value"})
    await assert_violates(migrator_tx, insert, {"key": "test.some_value"}, match=UNIQUE)
    for key in ("nodot", "Upper.case", "trailing."):
        await assert_violates(migrator_tx, insert, {"key": key}, match=CHECK)


@pytest.mark.asyncio
async def test_profile_foreign_keys_to_academic_tables(migrator_tx) -> None:
    """PR 2 created these columns without foreign keys; PR 3 adds them."""
    catalog = await insert_catalog(migrator_tx)
    user_id = await insert_user(migrator_tx, "profile@example.edu")
    await migrator_tx.execute(
        text(
            "INSERT INTO instructor_profiles (user_id, employee_number, department_id) "
            "VALUES (:user_id, 'E1', :dept)"
        ),
        {"user_id": user_id, "dept": catalog.department_id},
    )
    for table, column, number in (
        ("student_profiles", "program_id", "student_number"),
        ("student_profiles", "admit_semester_id", "student_number"),
        ("staff_profiles", "department_id", "employee_number"),
    ):
        await assert_violates(
            migrator_tx,
            f"INSERT INTO {table} (user_id, {number}, {column}) VALUES (:user_id, 'N1', :missing)",
            {"user_id": user_id, "missing": uuid7()},
            match=FOREIGN_KEY,
        )


# --- scheduling ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("assignment", "match"),
    [
        ("enrolled_count = 31", "enrolled_within_capacity"),  # seat CHECK (database.md §4.4)
        ("enrolled_count = -1", "enrolled_within_capacity"),
        ("capacity = 10, enrolled_count = 11", "enrolled_within_capacity"),
        ("waitlist_capacity = -1", CHECK),
        ("status = 'full'", CHECK),
        ("attendance_warning_pct = 0", CHECK),
        ("attendance_warning_pct = 100.5", CHECK),
        ("late_policy = '[]'::jsonb", CHECK),
    ],
)
async def test_section_checks(migrator_tx, assignment: str, match: str) -> None:
    catalog = await insert_catalog(migrator_tx)
    await migrator_tx.execute(
        text("UPDATE sections SET enrolled_count = 30 WHERE id = :id"), {"id": catalog.section_id}
    )
    await assert_violates(
        migrator_tx,
        f"UPDATE sections SET {assignment} WHERE id = :id",
        {"id": catalog.section_id},
        match=match,
    )


@pytest.mark.asyncio
async def test_section_defaults_and_unique_code(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    row = (
        await migrator_tx.execute(
            text(
                "SELECT enrolled_count, waitlist_capacity, late_policy, grade_scale_id, "
                "attendance_warning_pct FROM sections WHERE id = :id"
            ),
            {"id": catalog.section_id},
        )
    ).one()
    assert (row.enrolled_count, row.waitlist_capacity, row.late_policy) == (0, 0, {})
    assert row.grade_scale_id is None and row.attendance_warning_pct is None
    await assert_violates(
        migrator_tx,
        "INSERT INTO sections (id, course_id, semester_id, section_code, capacity) "
        "VALUES (:id, :course, :semester, '01', 20)",
        {"id": uuid7(), "course": catalog.course_id, "semester": catalog.semester_id},
        match=UNIQUE,
    )


@pytest.mark.asyncio
async def test_section_instructor_and_meeting_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    instructor = await insert_user(migrator_tx, "instructor@example.edu")
    assign = (
        "INSERT INTO section_instructors (id, section_id, instructor_user_id, role) "
        "VALUES (:id, :section, :user, :role)"
    )
    valid = {"section": catalog.section_id, "user": instructor, "role": "primary"}
    await migrator_tx.execute(text(assign), {"id": uuid7(), **valid})
    await assert_violates(migrator_tx, assign, {"id": uuid7(), **valid}, match=UNIQUE)
    await assert_violates(
        migrator_tx,
        assign,
        {**valid, "id": uuid7(), "user": await insert_user(migrator_tx), "role": "grader"},
        match=CHECK,
    )
    room_id = uuid7()
    await migrator_tx.execute(
        text("INSERT INTO rooms (id, code, building, capacity) VALUES (:id, 'B-101', 'B', 40)"),
        {"id": room_id},
    )
    meeting = (
        "INSERT INTO section_meetings (id, section_id, weekday, start_time, end_time, room_id) "
        "VALUES (:id, :section, :weekday, :start, :end, :room)"
    )
    valid_meeting = {
        "section": catalog.section_id,
        "weekday": 1,
        "start": "09:00",
        "end": "10:15",
        "room": room_id,
    }

    def as_times(values: dict) -> dict:
        return {
            **values,
            "start": time.fromisoformat(values["start"]),
            "end": time.fromisoformat(values["end"]),
        }

    await migrator_tx.execute(text(meeting), as_times({"id": uuid7(), **valid_meeting}))
    for change in ({"weekday": 0}, {"weekday": 8}, {"end": "09:00"}):
        await assert_violates(
            migrator_tx, meeting, as_times({**valid_meeting, "id": uuid7(), **change}), match=CHECK
        )
    await assert_violates(
        migrator_tx,
        meeting,
        as_times({**valid_meeting, "id": uuid7(), "room": uuid7()}),
        match=FOREIGN_KEY,
    )


@pytest.mark.asyncio
async def test_room_capacity_must_be_positive(migrator_tx) -> None:
    await assert_violates(
        migrator_tx,
        "INSERT INTO rooms (id, code, capacity) VALUES (:id, 'X-1', 0)",
        {"id": uuid7()},
        match=CHECK,
    )


# --- reference seed: Q-01, Q-04, Q-09 defaults ---------------------------------------------


@pytest.mark.asyncio
async def test_settings_seed_has_the_approved_defaults(migrator_tx, reference_data) -> None:
    rows = dict(
        (await migrator_tx.execute(text("SELECT key, value FROM academic_settings"))).tuples().all()
    )
    assert {setting.key for setting in ACADEMIC_SETTINGS} <= rows.keys()
    assert rows["registration.min_credits_per_term"] == 12
    assert rows["registration.max_credits_per_term"] == 18
    assert rows["attendance.warning_pct"] == 20
    assert rows["gpa.repeat_policy"] == "latest_attempt_counts"
    assert rows["gpa.default_grade_scale"] == DEFAULT_GRADE_SCALE
    assert rows["gpa.default_grade_scale_is_placeholder"] is True
    assert rows["retention.ai_conversations_days"] == 90
    assert rows["retention.audit_log_days"] == 1825


@pytest.mark.asyncio
async def test_default_grade_scale_seed(migrator_tx, reference_data) -> None:
    rows = (
        await migrator_tx.execute(
            text(
                "SELECT e.letter, e.min_score, e.grade_points, e.counts_in_gpa "
                "FROM grade_scale_entries e JOIN grade_scales s ON s.id = e.grade_scale_id "
                "WHERE s.name = :name"
            ),
            {"name": DEFAULT_GRADE_SCALE},
        )
    ).all()
    seeded = {row.letter: row for row in rows}
    assert seeded.keys() == {entry.letter for entry in DEFAULT_GRADE_SCALE_ENTRIES}
    assert seeded["A"].grade_points == Decimal("4.00") and seeded["A"].min_score == 90
    # Q-01: W, I and P are excluded from the GPA.
    assert {letter for letter, row in seeded.items() if not row.counts_in_gpa} == {"W", "I", "P"}


@pytest.mark.asyncio
async def test_seed_keeps_university_edits(role_engines, reference_data) -> None:
    from app.seed.reference import seed_reference

    key = "registration.max_credits_per_term"
    engine = role_engines["app_migrator"]
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE academic_settings SET value = '21'::jsonb WHERE key = :key"),
                {"key": key},
            )
            await connection.execute(
                text(
                    "UPDATE grade_scale_entries SET min_score = 85 WHERE letter = 'A' AND "
                    "grade_scale_id = (SELECT id FROM grade_scales WHERE name = :name)"
                ),
                {"name": DEFAULT_GRADE_SCALE},
            )
        async with engine.begin() as connection:
            await seed_reference(connection)
        async with engine.connect() as connection:
            value = await connection.scalar(
                text("SELECT value FROM academic_settings WHERE key = :key"), {"key": key}
            )
            min_score = await connection.scalar(
                text(
                    "SELECT min_score FROM grade_scale_entries WHERE letter = 'A' AND "
                    "grade_scale_id = (SELECT id FROM grade_scales WHERE name = :name)"
                ),
                {"name": DEFAULT_GRADE_SCALE},
            )
            counts = (
                await connection.execute(
                    text(
                        "SELECT (SELECT count(*) FROM academic_settings), "
                        "(SELECT count(*) FROM grade_scales), "
                        "(SELECT count(*) FROM grade_scale_entries)"
                    )
                )
            ).one()
        assert value == 21 and min_score == 85
        assert counts == (len(ACADEMIC_SETTINGS), 1, len(DEFAULT_GRADE_SCALE_ENTRIES))
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                text("UPDATE academic_settings SET value = '18'::jsonb WHERE key = :key"),
                {"key": key},
            )
            await connection.execute(
                text(
                    "UPDATE grade_scale_entries SET min_score = 90 WHERE letter = 'A' AND "
                    "grade_scale_id = (SELECT id FROM grade_scales WHERE name = :name)"
                ),
                {"name": DEFAULT_GRADE_SCALE},
            )


# --- role access (ADR-024, task §4.2) -----------------------------------------------------


@pytest.mark.asyncio
async def test_worker_reads_only_gpa_tables_and_writes_nothing(role_engines) -> None:
    async with role_engines["app_worker"].connect() as connection:
        for table in ("sections", "courses", "grade_scales", "grade_scale_entries"):
            await connection.execute(text(f"SELECT * FROM {table} LIMIT 1"))
        for statement in (
            "SELECT * FROM departments",
            "SELECT * FROM programs",
            "SELECT * FROM semesters",
            "SELECT * FROM section_instructors",
            "SELECT * FROM academic_settings",
            # Task §10 item 17: no worker writes to sections.
            "INSERT INTO sections (id) VALUES (gen_random_uuid())",
            "UPDATE sections SET enrolled_count = enrolled_count + 1",
            "DELETE FROM sections",
            "UPDATE grade_scale_entries SET grade_points = 4",
            "UPDATE courses SET credits = 4",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_api_cannot_delete_catalog_sections_or_settings(role_engines) -> None:
    async with role_engines["app_api"].connect() as connection:
        for table in (
            "departments",
            "programs",
            "courses",
            "semesters",
            "sections",
            "rooms",
            "grade_scales",
            "academic_settings",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"DELETE FROM {table}"))
            await connection.rollback()


# --- RLS helper functions (task §4.3) -----------------------------------------------------


async def set_context(connection, user_id: UUID | None, roles: str) -> None:
    await connection.execute(
        text(
            "SELECT set_config('app.current_user_id', :user_id, true), "
            "set_config('app.current_roles', :roles, true)"
        ),
        {"user_id": str(user_id) if user_id else "", "roles": roles},
    )


@pytest.mark.asyncio
async def test_teaches_section(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    teacher = await insert_user(migrator_tx, "teacher@example.edu")
    other = await insert_user(migrator_tx, "other@example.edu")
    await migrator_tx.execute(
        text(
            "INSERT INTO section_instructors (id, section_id, instructor_user_id) "
            "VALUES (:id, :section, :user)"
        ),
        {"id": uuid7(), "section": catalog.section_id, "user": teacher},
    )
    check = text("SELECT app.teaches_section(:section)")
    cases = (
        (teacher, "instructor", True),
        (teacher, "student", False),  # the instructor role must be active
        (other, "instructor", False),
        (None, "", False),  # no context sees nothing
    )
    for user_id, roles, expected in cases:
        await set_context(migrator_tx, user_id, roles)
        assert await migrator_tx.scalar(check, {"section": catalog.section_id}) is expected


@pytest.mark.asyncio
async def test_in_department_scope(migrator_tx, reference_data) -> None:
    catalog = await insert_catalog(migrator_tx)
    other_department = (await insert_catalog(migrator_tx, suffix="X")).department_id
    head = await insert_user(migrator_tx, "head@example.edu")
    expired_head = await insert_user(migrator_tx, "expired@example.edu")
    student = await insert_user(migrator_tx, "student@example.edu")
    grant = (
        "INSERT INTO user_roles (id, user_id, role_id, scope_type, scope_id, expires_at) "
        "VALUES (:id, :user, :role, :scope_type, :scope_id, CAST(:expires_at AS timestamptz))"
    )
    dept_head = await role_id(migrator_tx, "dept_head")
    for user, role, scope_type, scope_id, expires_at in (
        (head, dept_head, "department", catalog.department_id, None),
        (
            expired_head,
            dept_head,
            "department",
            catalog.department_id,
            datetime.fromisoformat("2020-01-01T00:00:00+00:00"),
        ),
        (student, await role_id(migrator_tx, "student"), "global", None, None),
    ):
        await migrator_tx.execute(
            text(grant),
            {
                "id": uuid7(),
                "user": user,
                "role": role,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "expires_at": expires_at,
            },
        )
    check = text("SELECT app.in_department_scope(:department)")
    cases = (
        (head, "dept_head", catalog.department_id, True),
        (head, "dept_head", other_department, False),
        (head, "instructor", catalog.department_id, False),  # dept_head role not active
        (expired_head, "dept_head", catalog.department_id, False),
        (student, "student", catalog.department_id, False),  # global grants never widen scope
        (None, "", catalog.department_id, False),
    )
    for user_id, roles, department, expected in cases:
        await set_context(migrator_tx, user_id, roles)
        assert await migrator_tx.scalar(check, {"department": department}) is expected


@pytest.mark.asyncio
async def test_rls_helpers_are_callable_by_api_only(role_engines) -> None:
    queries = (
        "SELECT app.teaches_section(gen_random_uuid())",
        "SELECT app.in_department_scope(gen_random_uuid())",
    )
    async with role_engines["app_api"].connect() as connection:
        for query in queries:
            assert await connection.scalar(text(query)) is False
    async with role_engines["app_worker"].connect() as connection:
        for query in queries:
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(query))
            await connection.rollback()
