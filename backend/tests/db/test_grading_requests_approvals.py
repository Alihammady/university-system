"""Grading, requests and approvals (Phase 3 PR 5): constraints, grade immutability, approval
rules, seeds and the worker's expiry-only limit (task §10 items 3, 5, 6 and 16)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7
from app.modules.approvals.defaults import APPROVAL_POLICIES
from app.modules.requests.defaults import REQUEST_ROUTES
from tests.conftest import assert_violates
from tests.db.test_academics_scheduling import insert_catalog
from tests.db.test_identity import insert_user
from tests.db.test_registration_teaching import enroll

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"
FOREIGN_KEY = "violates foreign key constraint"
IMMUTABLE = "immutable"
NOW = datetime(2027, 12, 20, 10, 0, tzinfo=UTC)


async def insert_enrollment(connection) -> UUID:
    catalog = await insert_catalog(connection)
    return await enroll(connection, catalog.section_id, await insert_user(connection))


async def insert_final_grade(
    connection, enrollment_id: UUID, *, status: str = "published", version: int = 1
) -> UUID:
    grade_id = uuid7()
    published = status in ("published", "superseded")
    await connection.execute(
        text(
            "INSERT INTO final_grades (id, enrollment_id, version, numeric_score, letter, "
            "grade_points, status, published_at) "
            "VALUES (:id, :enrollment, :version, 85, 'B', 3, :status, :published_at)"
        ),
        {
            "id": grade_id,
            "enrollment": enrollment_id,
            "version": version,
            "status": status,
            "published_at": NOW if published else None,
        },
    )
    return grade_id


async def insert_change_request(connection, grade_id: UUID, status: str = "approved") -> UUID:
    request_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO grade_change_requests (id, final_grade_id, requested_by, proposed_score, "
            "proposed_letter, reason, status) VALUES (:id, :grade, :by, 91, 'A', "
            "'Marking error on question 3', :status)"
        ),
        {
            "id": request_id,
            "grade": grade_id,
            "by": await insert_user(connection, f"{request_id}@example.edu"),
            "status": status,
        },
    )
    return request_id


async def set_amendment(connection, amendment_id: UUID | None) -> None:
    await connection.execute(
        text("SELECT set_config('app.grade_amendment_id', :id, true)"),
        {"id": str(amendment_id) if amendment_id else ""},
    )


# --- grade items and scores ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_grade_item_and_score_rules(migrator_tx) -> None:
    catalog = await insert_catalog(migrator_tx)
    enrollment = await enroll(migrator_tx, catalog.section_id, await insert_user(migrator_tx))
    item = (
        "INSERT INTO grade_items (id, section_id, name, weight) "
        "VALUES (:id, :section, :name, :weight)"
    )
    item_id = uuid7()
    await migrator_tx.execute(
        text(item), {"id": item_id, "section": catalog.section_id, "name": "Midterm", "weight": 30}
    )
    await assert_violates(
        migrator_tx,
        item,
        {"id": uuid7(), "section": catalog.section_id, "name": "Midterm", "weight": 30},
        match=UNIQUE,
    )
    for weight in (0, 100.5):
        await assert_violates(
            migrator_tx,
            item,
            {"id": uuid7(), "section": catalog.section_id, "name": f"W{weight}", "weight": weight},
            match=CHECK,
        )
    score = (
        "INSERT INTO scores (id, grade_item_id, enrollment_id, score, status, released_at) "
        "VALUES (:id, :item, :enrollment, :score, :status, :released_at)"
    )
    valid = {"item": item_id, "enrollment": enrollment, "score": 25, "status": "draft"}
    await migrator_tx.execute(text(score), {"id": uuid7(), **valid, "released_at": None})
    await assert_violates(
        migrator_tx, score, {"id": uuid7(), **valid, "released_at": None}, match=UNIQUE
    )
    other = await enroll(migrator_tx, catalog.section_id, await insert_user(migrator_tx, "o@x.edu"))
    for change in (
        {"score": -1},
        {"status": "released"},  # released needs released_at
        {"released_at": NOW},  # a draft has none
        {"status": "final"},
    ):
        await assert_violates(
            migrator_tx,
            score,
            {"released_at": None, **valid, "id": uuid7(), "enrollment": other, **change},
            match=CHECK,
        )


# --- final grades -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_one_current_final_grade_per_enrollment(migrator_tx) -> None:
    enrollment = await insert_enrollment(migrator_tx)
    await insert_final_grade(migrator_tx, enrollment, status="draft")
    with pytest.raises(DBAPIError, match=UNIQUE):
        async with migrator_tx.begin_nested():
            await insert_final_grade(migrator_tx, enrollment, status="draft", version=2)
    with pytest.raises(DBAPIError, match=UNIQUE):  # (enrollment, version) is unique too
        async with migrator_tx.begin_nested():
            await insert_final_grade(migrator_tx, enrollment, status="superseded")
    # Superseded history does not count as current.
    await insert_final_grade(migrator_tx, enrollment, status="superseded", version=3)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("assignment", "match"),
    [
        ("status = 'graded'", CHECK),
        ("version = 0", CHECK),
        ("numeric_score = 101", CHECK),
        ("status = 'submitted', letter = NULL", "letter_required_after_draft"),
        ("status = 'published'", "published_at_matches_status"),
        ("published_at = now()", "published_at_matches_status"),
    ],
)
async def test_final_grade_checks(migrator_tx, assignment: str, match: str) -> None:
    grade_id = await insert_final_grade(
        migrator_tx, await insert_enrollment(migrator_tx), status="draft"
    )
    await assert_violates(
        migrator_tx,
        f"UPDATE final_grades SET {assignment} WHERE id = :id",
        {"id": grade_id},
        match=match,
    )


@pytest.mark.asyncio
async def test_unpublished_grades_can_change(migrator_tx) -> None:
    grade_id = await insert_final_grade(
        migrator_tx, await insert_enrollment(migrator_tx), status="draft"
    )
    for status in ("submitted", "approved"):
        await migrator_tx.execute(
            text("UPDATE final_grades SET status = :s, letter = 'A' WHERE id = :id"),
            {"s": status, "id": grade_id},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE final_grades SET letter = 'A' WHERE id = :id",
        "UPDATE final_grades SET status = 'superseded' WHERE id = :id",
        "DELETE FROM final_grades WHERE id = :id",
    ],
)
async def test_published_grade_is_immutable(migrator_tx, statement: str) -> None:
    """Task §10 item 5: even the table owner cannot edit a published grade directly."""
    grade_id = await insert_final_grade(migrator_tx, await insert_enrollment(migrator_tx))
    await assert_violates(migrator_tx, statement, {"id": grade_id}, match=IMMUTABLE)


@pytest.mark.asyncio
async def test_approved_amendment_supersedes_and_adds_a_version(migrator_tx) -> None:
    enrollment = await insert_enrollment(migrator_tx)
    grade_id = await insert_final_grade(migrator_tx, enrollment)
    amendment = await insert_change_request(migrator_tx, grade_id)
    await set_amendment(migrator_tx, amendment)
    # Only the status may change, and only to superseded.
    for assignment in ("status = 'superseded', letter = 'A'", "status = 'approved'"):
        await assert_violates(
            migrator_tx,
            f"UPDATE final_grades SET {assignment} WHERE id = :id",
            {"id": grade_id},
            match="may only mark",
        )
    await migrator_tx.execute(
        text("UPDATE final_grades SET status = 'superseded' WHERE id = :id"), {"id": grade_id}
    )
    new_id = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO final_grades (id, enrollment_id, version, numeric_score, letter, "
            "grade_points, status, published_at, amendment_id) "
            "VALUES (:id, :enrollment, 2, 91, 'A', 4, 'published', now(), :amendment)"
        ),
        {"id": new_id, "enrollment": enrollment, "amendment": amendment},
    )
    await migrator_tx.execute(
        text("UPDATE grade_change_requests SET status = 'applied' WHERE id = :id"),
        {"id": amendment},
    )
    versions = (
        await migrator_tx.execute(
            text(
                "SELECT version, status, letter FROM final_grades "
                "WHERE enrollment_id = :e ORDER BY version"
            ),
            {"e": enrollment},
        )
    ).all()
    assert [tuple(v) for v in versions] == [(1, "superseded", "B"), (2, "published", "A")]
    # The superseded version can never change again, even with the amendment still set.
    await assert_violates(
        migrator_tx,
        "UPDATE final_grades SET status = 'published' WHERE id = :id",
        {"id": grade_id},
        match=IMMUTABLE,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["pending", "rejected", "other_grade", "unknown_id", "unset"])
async def test_amendment_must_be_approved_and_for_this_grade(migrator_tx, case: str) -> None:
    grade_id = await insert_final_grade(migrator_tx, await insert_enrollment(migrator_tx))
    if case in ("pending", "rejected"):
        amendment = await insert_change_request(migrator_tx, grade_id, status=case)
    elif case == "other_grade":
        other_grade = await insert_final_grade(
            migrator_tx, await enroll_again(migrator_tx), status="published"
        )
        amendment = await insert_change_request(migrator_tx, other_grade)
    elif case == "unknown_id":
        amendment = uuid7()
    else:
        amendment = None
    await set_amendment(migrator_tx, amendment)
    await assert_violates(
        migrator_tx,
        "UPDATE final_grades SET status = 'superseded' WHERE id = :id",
        {"id": grade_id},
        match=IMMUTABLE,
    )


async def enroll_again(connection) -> UUID:
    """A second enrollment in a separate catalog."""
    catalog = await insert_catalog(connection, suffix="Z")
    return await enroll(connection, catalog.section_id, await insert_user(connection, "z@x.edu"))


@pytest.mark.asyncio
async def test_grade_change_request_rules(migrator_tx) -> None:
    grade_id = await insert_final_grade(migrator_tx, await insert_enrollment(migrator_tx))
    requester = await insert_user(migrator_tx, "req@example.edu")
    insert = (
        "INSERT INTO grade_change_requests (id, final_grade_id, requested_by, proposed_score, "
        "proposed_letter, reason, status) VALUES (:id, :grade, :by, :score, :letter, :reason, "
        ":status)"
    )
    valid = {
        "grade": grade_id,
        "by": requester,
        "score": 90,
        "letter": "A",
        "reason": "Recount",
        "status": "pending",
    }
    await migrator_tx.execute(text(insert), {"id": uuid7(), **valid})
    for change in (
        {"reason": ""},
        {"score": None, "letter": None},
        {"score": 120},
        {"status": "done"},
    ):
        await assert_violates(migrator_tx, insert, {**valid, "id": uuid7(), **change}, match=CHECK)


# --- requests ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_academic_request_and_step_rules(migrator_tx, reference_data) -> None:
    student = await insert_user(migrator_tx, "student@example.edu")
    request = (
        "INSERT INTO academic_requests (id, student_user_id, type, status) "
        "VALUES (:id, :student, :type, :status)"
    )
    request_id = uuid7()
    await migrator_tx.execute(
        text(request),
        {"id": request_id, "student": student, "type": "grade_review", "status": "submitted"},
    )
    for change in ({"type": "transfer"}, {"status": "closed"}):
        await assert_violates(
            migrator_tx,
            request,
            {"id": uuid7(), "student": student, "type": "general", "status": "submitted", **change},
            match=CHECK,
        )
    step = (
        "INSERT INTO request_steps (id, request_id, step_no, decision, decided_at) "
        "VALUES (:id, :request, :step_no, :decision, :decided_at)"
    )
    step_id = uuid7()
    await migrator_tx.execute(
        text(step),
        {"id": step_id, "request": request_id, "step_no": 1, "decision": None, "decided_at": None},
    )
    assert (
        await migrator_tx.scalar(
            text("SELECT assignee_role FROM request_steps WHERE id = :id"), {"id": step_id}
        )
        == "registrar"
    )
    await assert_violates(
        migrator_tx,
        step,
        {"id": uuid7(), "request": request_id, "step_no": 1, "decision": None, "decided_at": None},
        match=UNIQUE,
    )
    for change in (
        {"decision": "approve", "decided_at": None},
        {"decision": None, "decided_at": NOW},
        {"decision": "escalate", "decided_at": NOW},
        {"step_no": 0},
    ):
        await assert_violates(
            migrator_tx,
            step,
            {
                "id": uuid7(),
                "request": request_id,
                "step_no": 2,
                "decision": None,
                "decided_at": None,
                **change,
            },
            match=CHECK,
        )
    # Steps and routes name a real role: the advisor role does not exist (ADR-019).
    await assert_violates(
        migrator_tx,
        "INSERT INTO request_steps (id, request_id, step_no, assignee_role) "
        "VALUES (:id, :request, 3, 'advisor')",
        {"id": uuid7(), "request": request_id},
        match=FOREIGN_KEY,
    )
    await assert_violates(
        migrator_tx,
        "INSERT INTO request_routes (id, request_type, step_no, assignee_role) "
        "VALUES (:id, 'general', 9, 'advisor')",
        {"id": uuid7()},
        match=FOREIGN_KEY,
    )


# --- approvals ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approval_policy_rules(migrator_tx, reference_data) -> None:
    insert = (
        "INSERT INTO approval_policies (id, operation, mode, approver_permission, min_approvers) "
        "VALUES (:id, :operation, :mode, :permission, :min)"
    )
    valid = {"operation": "test.op", "mode": "single", "permission": "bulk:approve", "min": 1}
    for change in (
        {"mode": "automatic"},  # automatic has no approver
        {"permission": None},  # single needs one
        {"mode": "automatic", "permission": None, "min": 1},
        {"mode": "majority"},
        {"operation": "NoDot"},
    ):
        await assert_violates(migrator_tx, insert, {**valid, "id": uuid7(), **change}, match=CHECK)
    await assert_violates(
        migrator_tx,
        insert,
        {**valid, "id": uuid7(), "permission": "made:up"},
        match=FOREIGN_KEY,
    )
    await assert_violates(
        migrator_tx, insert, {**valid, "id": uuid7(), "operation": "grade.amend"}, match=UNIQUE
    )


async def insert_approval(
    connection,
    requester: UUID,
    *,
    status: str = "pending",
    decided_by: UUID | None = None,
    stale: bool = False,
) -> UUID:
    approval_id = uuid7()
    created = datetime.now(UTC) - timedelta(days=20 if stale else 0, minutes=1)
    await connection.execute(
        text(
            "INSERT INTO approvals (id, operation, target_type, target_id, requested_by, status, "
            "decided_by, decided_at, created_at, expires_at) VALUES (:id, 'bulk.operation', "
            "'bulk_job', :target, :requester, :status, :decided_by, :decided_at, :created, "
            ":expires)"
        ),
        {
            "id": approval_id,
            "target": uuid7(),
            "requester": requester,
            "status": status,
            "decided_by": decided_by,
            "decided_at": datetime.now(UTC) if decided_by else None,
            "created": created,
            "expires": created + timedelta(days=14),
        },
    )
    return approval_id


@pytest.mark.asyncio
async def test_approval_rules(migrator_tx, reference_data) -> None:
    requester = await insert_user(migrator_tx, "requester@example.edu")
    approver = await insert_user(migrator_tx, "approver@example.edu")
    approval_id = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO approvals (id, operation, target_type, requested_by) "
            "VALUES (:id, 'bulk.operation', 'bulk_job', :requester)"
        ),
        {"id": approval_id, "requester": requester},
    )
    created, expires = (
        await migrator_tx.execute(
            text("SELECT created_at, expires_at FROM approvals WHERE id = :id"),
            {"id": approval_id},
        )
    ).one()
    assert expires - created == timedelta(days=14)  # security.md §5 default
    # Task §10 item 6: the requester can never approve.
    await assert_violates(
        migrator_tx,
        "UPDATE approvals SET status = 'approved', decided_by = requested_by, decided_at = now() "
        "WHERE id = :id",
        {"id": approval_id},
        match="requester_not_approver",
    )
    for assignment in (
        "status = 'expired', decided_by = :approver, decided_at = now()",
        "status = 'approved'",  # an approval names its approver
        "decided_by = :approver, decided_at = now()",  # pending has no decision
        "status = 'cancelled'",
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE approvals SET {assignment} WHERE id = :id",
            {"id": approval_id, "approver": approver},
            match=CHECK,
        )
    await migrator_tx.execute(
        text(
            "UPDATE approvals SET status = 'approved', decided_by = :approver, decided_at = now() "
            "WHERE id = :id"
        ),
        {"id": approval_id, "approver": approver},
    )
    await assert_violates(
        migrator_tx,
        "INSERT INTO approvals (id, operation, target_type, requested_by) "
        "VALUES (:id, 'no.such_operation', 'x', :requester)",
        {"id": uuid7(), "requester": requester},
        match=FOREIGN_KEY,
    )


# --- seeds --------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approval_policies_seed_matches_q02(migrator_tx, reference_data) -> None:
    rows = {
        row.operation: row
        for row in (
            await migrator_tx.execute(
                text(
                    "SELECT operation, mode, approver_permission, min_approvers, notify_roles "
                    "FROM approval_policies"
                )
            )
        ).all()
    }
    assert rows.keys() == {policy.operation for policy in APPROVAL_POLICIES}
    assert rows["grade.final_approval"].mode == "automatic"
    assert rows["grade.final_approval"].approver_permission is None
    assert rows["grade.amend"].approver_permission == "grade:approve_amendment"
    assert rows["grade.amend"].notify_roles == ["registrar"]
    assert rows["role.grant_privileged"].mode == rows["bulk.operation"].mode == "two_person"
    # Who holds each approver permission (security.md §5).
    holders = dict(
        (
            await migrator_tx.execute(
                text(
                    "SELECT p.code, array_agg(r.code ORDER BY r.code) FROM permissions p "
                    "LEFT JOIN role_permissions rp ON rp.permission_id = p.id "
                    "LEFT JOIN roles r ON r.id = rp.role_id "
                    "WHERE p.code IN (SELECT approver_permission FROM approval_policies) "
                    "GROUP BY p.code"
                )
            )
        )
        .tuples()
        .all()
    )
    assert holders == {
        "grade:approve_amendment": ["dept_head", "registrar"],
        "registration:approve_override": ["registrar"],
        "record:approve_correction": ["registrar"],
        "role:approve_grant": ["admin"],
        "bulk:approve": ["admin"],
        "ai_settings:approve_limits": [None],  # a designated approver, granted explicitly
    }


@pytest.mark.asyncio
async def test_request_routes_seed(migrator_tx, reference_data) -> None:
    rows = (
        await migrator_tx.execute(
            text("SELECT request_type, step_no, assignee_role FROM request_routes")
        )
    ).all()
    assert {tuple(row) for row in rows} == set(REQUEST_ROUTES)
    first_steps = {row.assignee_role for row in rows if row.step_no == 1}
    assert first_steps == {"registrar"}
    assert {row.request_type for row in rows if row.assignee_role == "dept_head"} == {
        "prerequisite_waiver",
        "grade_review",
    }


# --- worker: expiry only (task §10 item 16) ---------------------------------------------------


@dataclass(frozen=True)
class Approvals:
    stale: UUID
    fresh: UUID
    approved: UUID
    approver: UUID


@pytest.fixture
async def committed_approvals(role_engines, reference_data) -> AsyncIterator[Approvals]:
    engine = role_engines["app_migrator"]
    async with engine.begin() as connection:
        requester = await insert_user(connection, "expiry-requester@example.edu")
        approver = await insert_user(connection, "expiry-approver@example.edu")
        approvals = Approvals(
            stale=await insert_approval(connection, requester, stale=True),
            fresh=await insert_approval(connection, requester),
            approved=await insert_approval(
                connection, requester, status="approved", decided_by=approver, stale=True
            ),
            approver=approver,
        )
    try:
        yield approvals
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM approvals WHERE requested_by = :r"), {"r": requester}
            )
            await connection.execute(text("DELETE FROM users WHERE email LIKE 'expiry-%'"))


async def worker_update(engine, assignment: str, params: dict) -> None:
    async with engine.begin() as connection:
        await connection.execute(text(f"UPDATE approvals SET {assignment} WHERE id = :id"), params)


@pytest.mark.asyncio
async def test_worker_can_expire_a_stale_pending_approval(
    role_engines, committed_approvals
) -> None:
    worker = role_engines["app_worker"]
    await worker_update(worker, "status = 'expired'", {"id": committed_approvals.stale})
    async with worker.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT status, decided_by FROM approvals WHERE id = :id"),
                {"id": committed_approvals.stale},
            )
        ).one()
    assert tuple(row) == ("expired", None)
    # An expired row cannot be changed again.
    with pytest.raises(DBAPIError, match="may only expire"):
        await worker_update(worker, "status = 'pending'", {"id": committed_approvals.stale})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "assignment", "match"),
    [
        ("fresh", "status = 'expired'", "may only expire"),  # before expires_at
        ("stale", "status = 'approved'", "may only expire"),
        ("stale", "status = 'rejected'", "may only expire"),
        ("approved", "status = 'expired'", "may only expire"),  # already decided
        ("stale", "decided_by = :approver", PERMISSION_DENIED),
        ("stale", "status = 'expired', reason = 'x'", PERMISSION_DENIED),
        ("stale", "expires_at = now() + interval '1 day'", PERMISSION_DENIED),
    ],
)
async def test_worker_cannot_decide_or_change_approvals(
    role_engines, committed_approvals, target: str, assignment: str, match: str
) -> None:
    with pytest.raises(DBAPIError, match=match):
        await worker_update(
            role_engines["app_worker"],
            assignment,
            {"id": getattr(committed_approvals, target), "approver": committed_approvals.approver},
        )


@pytest.mark.asyncio
async def test_api_is_not_limited_by_the_worker_trigger(role_engines, committed_approvals) -> None:
    async with role_engines["app_api"].connect() as connection:
        await connection.execute(
            text(
                "UPDATE approvals SET status = 'approved', decided_by = :approver, "
                "decided_at = now() WHERE id = :id"
            ),
            {"id": committed_approvals.fresh, "approver": committed_approvals.approver},
        )
        await connection.rollback()


@pytest.mark.asyncio
async def test_worker_cannot_write_grades_or_policies(role_engines) -> None:
    async with role_engines["app_worker"].connect() as connection:
        await connection.execute(text("SELECT id, status FROM final_grades LIMIT 1"))
        await connection.rollback()
        for statement in (
            "INSERT INTO final_grades (id) VALUES (gen_random_uuid())",
            "UPDATE final_grades SET letter = 'A'",
            "DELETE FROM final_grades",
            "SELECT * FROM scores",
            "UPDATE scores SET score = 0",
            "INSERT INTO grade_change_requests (id) VALUES (gen_random_uuid())",
            "UPDATE grade_change_requests SET status = 'approved'",
            "INSERT INTO approval_policies (id) VALUES (gen_random_uuid())",
            "UPDATE approval_policies SET mode = 'automatic'",
            "DELETE FROM approval_policies",
            "INSERT INTO approvals (id) VALUES (gen_random_uuid())",
            "DELETE FROM approvals",
            "SELECT * FROM academic_requests",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_api_cannot_delete_grades_requests_or_approvals(role_engines) -> None:
    async with role_engines["app_api"].connect() as connection:
        for table in (
            "scores",
            "final_grades",
            "grade_change_requests",
            "academic_requests",
            "request_steps",
            "approval_policies",
            "approvals",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"DELETE FROM {table}"))
            await connection.rollback()
