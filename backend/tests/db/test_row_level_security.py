"""Row-level security matrix (Phase 3 PR 9; task §10 item 9; docs/security.md §3.3).

Two departments, A and B, each with one section, one enrolled student and one row in every RLS
table. Each actor's session context is set with the production helper (app.core.db.context),
and the test compares the rows each actor sees with the expected side (A, B or both).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.db.base import uuid7
from app.core.db.context import RLSContext, set_rls_context
from tests.db.test_academics_scheduling import insert_catalog
from tests.db.test_identity import insert_user, role_id

RLS_TABLES = (
    "enrollments",
    "final_grades",
    "scores",
    "submissions",
    "attendance_records",
    "risk_predictions",
    "risk_alerts",
)
RISK_TABLES = {"risk_predictions", "risk_alerts"}


@dataclass
class Side:
    """The rows created for one department; maps table -> row id."""

    department_id: UUID
    section_id: UUID
    student_id: UUID
    rows: dict[str, UUID] = field(default_factory=dict)


@dataclass
class World:
    a: Side
    b: Side
    users: dict[str, UUID]


async def build_side(connection, suffix: str, email: str, model_id: UUID) -> Side:
    catalog = await insert_catalog(connection, suffix=suffix)
    student = await insert_user(connection, email)
    side = Side(catalog.department_id, catalog.section_id, student)
    ids = {table: uuid7() for table in RLS_TABLES}
    item, assessment, session = uuid7(), uuid7(), uuid7()
    params = {"section": catalog.section_id, "student": student, "model": model_id, **ids}
    for statement in (
        "INSERT INTO enrollments (id, student_user_id, section_id) "
        "VALUES (:enrollments, :student, :section)",
        "INSERT INTO final_grades (id, enrollment_id, status) VALUES (:final_grades, "
        ":enrollments, 'draft')",
        f"INSERT INTO grade_items (id, section_id, name, weight) VALUES ('{item}', :section, "
        "'Midterm', 30)",
        f"INSERT INTO scores (id, grade_item_id, enrollment_id, score) VALUES (:scores, '{item}', "
        ":enrollments, 25)",
        f"INSERT INTO assessments (id, section_id, type, title, max_points) VALUES "
        f"('{assessment}', :section, 'assignment', 'HW1', 10)",
        f"INSERT INTO submissions (id, assessment_id, enrollment_id, started_at) VALUES "
        f"(:submissions, '{assessment}', :enrollments, now())",
        f"INSERT INTO attendance_sessions (id, section_id, meeting_date) VALUES ('{session}', "
        ":section, '2027-10-04')",
        f"INSERT INTO attendance_records (id, attendance_session_id, enrollment_id, status) "
        f"VALUES (:attendance_records, '{session}', :enrollments, 'present')",
        "INSERT INTO risk_predictions (id, student_user_id, section_id, model_id, risk_score, "
        "risk_level) VALUES (:risk_predictions, :student, :section, :model, 0.9, 'high')",
        "INSERT INTO risk_alerts (id, risk_prediction_id, student_user_id) VALUES "
        "(:risk_alerts, :risk_predictions, :student)",
    ):
        await connection.execute(text(statement), params)
    side.rows = ids
    return side


async def grant(connection, user: UUID, role: str, scope: UUID | None = None) -> None:
    await connection.execute(
        text(
            "INSERT INTO user_roles (id, user_id, role_id, scope_type, scope_id) "
            "VALUES (:id, :user, :role, :scope_type, :scope)"
        ),
        {
            "id": uuid7(),
            "user": user,
            "role": await role_id(connection, role),
            "scope_type": "department" if scope else "global",
            "scope": scope,
        },
    )


@pytest.fixture
async def world(role_engines, reference_data) -> AsyncIterator[World]:
    engine = role_engines["app_migrator"]
    async with engine.begin() as connection:
        model_id = uuid7()
        await connection.execute(
            text(
                "INSERT INTO ml_models (id, name, version, kind, data_source) "
                "VALUES (:id, 'rls_test', '1', 'risk', 'synthetic')"
            ),
            {"id": model_id},
        )
        a = await build_side(connection, "A", "rls-student-a@example.edu", model_id)
        b = await build_side(connection, "BB", "rls-student-b@example.edu", model_id)
        users = {
            name: await insert_user(connection, f"rls-{name}@example.edu")
            for name in ("instructor", "head", "registrar", "admin", "expired_head")
        }
        await connection.execute(
            text(
                "INSERT INTO section_instructors (id, section_id, instructor_user_id) "
                "VALUES (:id, :section, :user)"
            ),
            {"id": uuid7(), "section": a.section_id, "user": users["instructor"]},
        )
        await grant(connection, a.student_id, "student")
        await grant(connection, b.student_id, "student")
        await grant(connection, users["instructor"], "instructor")
        await grant(connection, users["head"], "dept_head", a.department_id)
        await grant(connection, users["registrar"], "registrar")
        await grant(connection, users["admin"], "admin", b.department_id)
        await grant(connection, users["expired_head"], "dept_head", a.department_id)
        await connection.execute(
            text("UPDATE user_roles SET expires_at = '2020-01-01' WHERE user_id = :u"),
            {"u": users["expired_head"]},
        )
    try:
        yield World(a, b, users)
    finally:
        async with engine.begin() as connection:
            for statement in (
                "DELETE FROM risk_alerts WHERE student_user_id IN (:sa, :sb)",
                "DELETE FROM risk_predictions WHERE student_user_id IN (:sa, :sb)",
                "DELETE FROM ml_models WHERE name = 'rls_test'",
                "DELETE FROM attendance_records WHERE enrollment_id IN "
                "(SELECT id FROM enrollments WHERE student_user_id IN (:sa, :sb))",
                "DELETE FROM attendance_sessions WHERE section_id IN (:xa, :xb)",
                "DELETE FROM submissions WHERE enrollment_id IN "
                "(SELECT id FROM enrollments WHERE student_user_id IN (:sa, :sb))",
                "DELETE FROM assessments WHERE section_id IN (:xa, :xb)",
                "DELETE FROM scores WHERE enrollment_id IN "
                "(SELECT id FROM enrollments WHERE student_user_id IN (:sa, :sb))",
                "DELETE FROM grade_items WHERE section_id IN (:xa, :xb)",
                "DELETE FROM final_grades WHERE enrollment_id IN "
                "(SELECT id FROM enrollments WHERE student_user_id IN (:sa, :sb))",
                "DELETE FROM enrollments WHERE student_user_id IN (:sa, :sb)",
                "DELETE FROM section_instructors WHERE section_id IN (:xa, :xb)",
                "DELETE FROM sections WHERE id IN (:xa, :xb)",
                "DELETE FROM courses WHERE department_id IN (:da, :db)",
                "DELETE FROM semesters WHERE code IN ('2028-FA', '2029-FA')",
                "DELETE FROM departments WHERE id IN (:da, :db)",
                "DELETE FROM user_roles WHERE user_id IN "
                "(SELECT id FROM users WHERE email LIKE 'rls-%')",
                "DELETE FROM users WHERE email LIKE 'rls-%'",
            ):
                await connection.execute(
                    text(statement),
                    {
                        "sa": a.student_id,
                        "sb": b.student_id,
                        "xa": a.section_id,
                        "xb": b.section_id,
                        "da": a.department_id,
                        "db": b.department_id,
                    },
                )


async def visible(
    engine: AsyncEngine, context: RLSContext | None, table: str, world: World
) -> set[str]:
    """Which sides' rows of ``table`` the context can see: a subset of {"A", "B"}."""
    async with AsyncSession(engine) as session, session.begin():
        if context is not None:
            await set_rls_context(session, context)
        ids = set((await session.execute(text(f"SELECT id FROM {table}"))).scalars())
    return {name for name, side in (("A", world.a), ("B", world.b)) if side.rows[table] in ids}


ENROLLMENT_SIDE_TABLES = tuple(t for t in RLS_TABLES if t not in RISK_TABLES)


def expected(table: str, enrollment_rows: set[str], risk_rows: set[str]) -> set[str]:
    return risk_rows if table in RISK_TABLES else enrollment_rows


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("actor", "roles", "enrollment_rows", "risk_rows"),
    [
        ("student_a", ("student",), {"A"}, set()),  # Q-07: no risk for students
        ("instructor", ("instructor",), {"A"}, {"A"}),  # Q-11: own sections
        ("head", ("dept_head",), {"A"}, set()),
        ("expired_head", ("dept_head",), set(), set()),
        ("registrar", ("registrar",), {"A", "B"}, {"A", "B"}),
        ("admin", ("admin",), {"B"}, set()),
        # Claiming a role the user does not hold widens nothing.
        ("student_a", ("registrar",), set(), set()),
        ("head", ("student",), set(), set()),
    ],
)
async def test_api_sees_only_rows_in_scope(
    role_engines, world: World, actor: str, roles: tuple[str, ...], enrollment_rows, risk_rows
) -> None:
    user_id = world.a.student_id if actor == "student_a" else world.users[actor]
    context = RLSContext(user_id=user_id, roles=roles)
    for table in RLS_TABLES:
        seen = await visible(role_engines["app_api"], context, table, world)
        assert seen == expected(table, enrollment_rows, risk_rows), (actor, roles, table)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "context",
    [None, RLSContext(), RLSContext(actor_kind="system"), RLSContext(roles=("registrar",))],
    ids=["no-context", "empty", "system-on-api", "roles-without-user"],
)
async def test_api_without_a_user_sees_nothing(role_engines, world: World, context) -> None:
    for table in RLS_TABLES:
        assert await visible(role_engines["app_api"], context, table, world) == set(), table


@pytest.mark.asyncio
async def test_worker_system_actor_sees_granted_tables(role_engines, world: World) -> None:
    worker = role_engines["app_worker"]
    for table in ("enrollments", "final_grades"):
        assert await visible(worker, RLSContext(actor_kind="system"), table, world) == {"A", "B"}
        assert await visible(worker, RLSContext(actor_kind="human"), table, world) == set()
        assert await visible(worker, None, table, world) == set()


@pytest.mark.asyncio
async def test_readonly_sees_no_protected_rows(engine_for, world: World) -> None:
    readonly = engine_for("app_readonly")
    for table in ("enrollments", "final_grades", "scores", "attendance_records"):
        assert await visible(readonly, RLSContext(actor_kind="system"), table, world) == set()


@pytest.mark.asyncio
async def test_rls_is_forced_on_every_protected_table(migrator_tx) -> None:
    rows = (
        await migrator_tx.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = ANY(:tables) AND relkind = 'r'"
            ),
            {"tables": list(RLS_TABLES)},
        )
    ).all()
    assert {r.relname for r in rows if r.relrowsecurity and r.relforcerowsecurity} == set(
        RLS_TABLES
    )


@pytest.mark.asyncio
async def test_api_cannot_update_rows_it_cannot_see(role_engines, world: World) -> None:
    async with AsyncSession(role_engines["app_api"]) as session, session.begin():
        await set_rls_context(
            session, RLSContext(user_id=world.users["instructor"], roles=("instructor",))
        )
        own = await session.execute(
            text("UPDATE scores SET score = 26 WHERE id = :id"), {"id": world.a.rows["scores"]}
        )
        other = await session.execute(
            text("UPDATE scores SET score = 0 WHERE id = :id"), {"id": world.b.rows["scores"]}
        )
        assert (own.rowcount, other.rowcount) == (1, 0)
        await session.rollback()
