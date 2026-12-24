"""Audit log, notifications, outbox and idempotency (Phase 3 PR 6): task §10 items 2 (audit
append-only), 7 (outbox atomicity), 8 (outbox concurrency), 10 (idempotency) and 18 (worker
outbox grants)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.core.db.base import uuid7
from app.core.outbox import add_event
from tests.conftest import assert_violates
from tests.db.test_identity import insert_user

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"
SHA = "b" * 64


async def insert_outbox(connection, event_type: str = events.GRADE_PUBLISHED) -> UUID:
    event_id = uuid7()
    await connection.execute(
        text(
            "INSERT INTO outbox (id, event_id, event_type, aggregate_type, payload) "
            "VALUES (:id, :event_id, :type, 'final_grade', '{}'::jsonb)"
        ),
        {"id": uuid7(), "event_id": event_id, "type": event_type},
    )
    return event_id


@pytest.fixture
async def clean_outbox(role_engines) -> AsyncIterator[None]:
    """Outbox tests commit rows; remove them (as the owner) so tests stay independent."""
    yield
    async with role_engines["app_migrator"].begin() as connection:
        await connection.execute(text("DELETE FROM outbox"))
        await connection.execute(text("DELETE FROM outbox_receipts"))
        await connection.execute(text("DELETE FROM idempotency_keys"))
        await connection.execute(text("DELETE FROM users WHERE email LIKE 'outbox-%'"))


# --- audit log ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_rows_route_to_monthly_partitions(migrator_tx) -> None:
    insert = (
        "INSERT INTO audit_log (id, occurred_at, actor_kind, action) "
        "VALUES (:id, :at, :kind, :action) RETURNING tableoid::regclass::text"
    )
    now = datetime.now(UTC)
    partition = await migrator_tx.scalar(
        text(insert), {"id": uuid7(), "at": now, "kind": "human", "action": "grade.publish"}
    )
    assert partition == f"audit_log_{now:%Y_%m}"
    for change in ({"kind": "robot"}, {"action": "Publish Grade"}):
        await assert_violates(
            migrator_tx,
            insert,
            {"id": uuid7(), "at": now, "kind": "human", "action": "grade.publish", **change},
            match=CHECK,
        )
    await assert_violates(
        migrator_tx,
        insert,
        {"id": uuid7(), "at": now + timedelta(days=3650), "kind": "system", "action": "x.y"},
        match="no partition",
    )


@pytest.mark.asyncio
async def test_audit_partitions_cover_the_next_twelve_months(migrator_tx) -> None:
    names = set(
        (
            await migrator_tx.execute(
                text(
                    "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
                    "WHERE i.inhparent = 'audit_log'::regclass"
                )
            )
        ).scalars()
    )
    month = datetime.now(UTC).replace(day=1)
    for _ in range(13):
        assert f"audit_log_{month:%Y_%m}" in names
        month = (month + timedelta(days=32)).replace(day=1)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["app_api", "app_worker"])
async def test_audit_log_is_append_only(role_engines, role: str) -> None:
    async with role_engines[role].begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO audit_log (id, actor_kind, action) "
                "VALUES (:id, 'system', 'test.append')"
            ),
            {"id": uuid7()},
        )
    async with role_engines[role].connect() as connection:
        for statement in (
            "UPDATE audit_log SET action = 'test.changed'",
            "DELETE FROM audit_log",
            "TRUNCATE audit_log",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()
    if role == "app_worker":  # the worker cannot read the audit log either
        async with role_engines[role].connect() as connection:
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text("SELECT * FROM audit_log"))


@pytest.mark.asyncio
async def test_audit_trigger_guards_every_role_but_the_migrator(migrator_tx) -> None:
    trigger = await migrator_tx.scalar(
        text(
            "SELECT pg_get_triggerdef(oid) FROM pg_trigger "
            "WHERE tgrelid = 'audit_log'::regclass AND tgname = 'trg_audit_log_append_only'"
        )
    )
    assert "BEFORE DELETE OR UPDATE" in trigger
    body = await migrator_tx.scalar(
        text("SELECT prosrc FROM pg_proc WHERE proname = 'reject_audit_log_change'")
    )
    assert "current_user <> 'app_migrator'" in body


@pytest.mark.asyncio
async def test_create_audit_partition_is_worker_only_and_idempotent(role_engines) -> None:
    month = "2040-02-17"
    try:
        async with role_engines["app_worker"].begin() as connection:
            first = await connection.scalar(text(f"SELECT app.create_audit_partition('{month}')"))
            second = await connection.scalar(text(f"SELECT app.create_audit_partition('{month}')"))
        assert first == second == "audit_log_2040_02"
        async with role_engines["app_migrator"].connect() as connection:
            owner, definer, config = (
                await connection.execute(
                    text(
                        "SELECT pg_get_userbyid(c.relowner), p.prosecdef, p.proconfig "
                        "FROM pg_class c, pg_proc p "
                        "WHERE c.relname = 'audit_log_2040_02' "
                        "AND p.proname = 'create_audit_partition'"
                    )
                )
            ).one()
        assert owner == "app_migrator" and definer and config == ["search_path=pg_catalog, public"]
        async with role_engines["app_api"].connect() as connection:
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"SELECT app.create_audit_partition('{month}')"))
    finally:
        async with role_engines["app_migrator"].begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS audit_log_2040_02"))


# --- outbox: atomicity, helper, grants, concurrency -----------------------------------------


@pytest.mark.asyncio
async def test_change_and_event_commit_or_roll_back_together(role_engines, clean_outbox) -> None:
    """Task §10 item 7, using the add_event helper as app_api."""
    api, worker = role_engines["app_api"], role_engines["app_worker"]
    async with api.begin() as connection:
        user_id = await insert_user(connection, "outbox-user@example.edu")

    async def change_with_event(commit: bool) -> UUID:
        key = uuid7()
        async with AsyncSession(api) as session:
            await session.execute(
                text(
                    "INSERT INTO idempotency_keys (id, user_id, key, endpoint, request_hash) "
                    "VALUES (:id, :user, :key, 'POST /enrollments', :hash)"
                ),
                {"id": uuid7(), "user": user_id, "key": str(key), "hash": SHA},
            )
            add_event(
                session,
                events.ENROLLMENT_CHANGED,
                ("enrollment", key),
                {"status": "enrolled"},
                actor_id=user_id,
                trace_id="trace-1",
            )
            await (session.commit() if commit else session.rollback())
        return key

    rolled_back = await change_with_event(commit=False)
    committed = await change_with_event(commit=True)
    async with worker.connect() as connection:
        rows = (
            await connection.execute(
                text("SELECT aggregate_id, payload FROM outbox ORDER BY created_at")
            )
        ).all()
        keys = set((await connection.execute(text("SELECT key FROM idempotency_keys"))).scalars())
    assert [row.aggregate_id for row in rows] == [committed]
    assert keys == {str(committed)}
    payload = rows[0].payload
    assert payload["status"] == "enrolled" and payload["trace_id"] == "trace-1"
    assert payload["actor_id"] == str(user_id) and payload["event_id"] and payload["occurred_at"]
    assert rolled_back not in {row.aggregate_id for row in rows}


def test_add_event_rejects_unknown_types() -> None:
    with pytest.raises(ValueError, match="unknown event type"):
        add_event(None, "GradeDeleted", ("final_grade", None), {})  # type: ignore[arg-type]
    # Catalogue from docs/module-interfaces.md §4, including the reserved events.
    assert {"SeatReleased", "WaitlistPromoted", "ApprovalExpired", "ProposalConfirmed"} <= (
        events.EVENT_TYPES
    )
    assert len(events.EVENT_TYPES) == 30


@pytest.mark.asyncio
async def test_api_may_only_insert_into_the_outbox(role_engines, clean_outbox) -> None:
    async with role_engines["app_api"].begin() as connection:
        await insert_outbox(connection)
    async with role_engines["app_api"].connect() as connection:
        for statement in (
            "SELECT * FROM outbox",
            "UPDATE outbox SET processed_at = now()",
            "DELETE FROM outbox",
            "SELECT * FROM outbox_receipts",
            "INSERT INTO outbox_receipts (consumer, event_id) VALUES ('x', gen_random_uuid())",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_worker_outbox_grants(role_engines, clean_outbox) -> None:
    """Task §10 item 18."""
    worker = role_engines["app_worker"]
    async with worker.begin() as connection:
        event_id = await insert_outbox(connection, events.APPROVAL_EXPIRED)
        await connection.execute(
            text(
                "UPDATE outbox SET processed_at = now(), attempts = attempts + 1, "
                "last_error = 'timeout', available_at = now() + interval '1 minute' "
                "WHERE event_id = :e"
            ),
            {"e": event_id},
        )
    async with worker.connect() as connection:
        for assignment in (
            "payload = '{}'::jsonb",
            "event_type = 'GradeAmended'",
            "event_id = gen_random_uuid()",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(
                    text(f"UPDATE outbox SET {assignment} WHERE event_id = :e"), {"e": event_id}
                )
            await connection.rollback()
        with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
            await connection.execute(text("DELETE FROM outbox"))


@pytest.mark.asyncio
async def test_outbox_checks(migrator_tx) -> None:
    await insert_outbox(migrator_tx)
    insert = (
        "INSERT INTO outbox (id, event_id, event_type, aggregate_type, payload, attempts) "
        "VALUES (:id, :event_id, :type, 'x', CAST(:payload AS jsonb), :attempts)"
    )
    valid = {"type": "GradePublished", "payload": "{}", "attempts": 0}
    for change in ({"type": "grade_published"}, {"payload": "[]"}, {"attempts": -1}):
        await assert_violates(
            migrator_tx,
            insert,
            {**valid, "id": uuid7(), "event_id": uuid7(), **change},
            match=CHECK,
        )
    event_id = uuid7()
    await migrator_tx.execute(text(insert), {**valid, "id": uuid7(), "event_id": event_id})
    await assert_violates(
        migrator_tx, insert, {**valid, "id": uuid7(), "event_id": event_id}, match=UNIQUE
    )


async def claim_one(engine, hold: asyncio.Event, claimed: list[UUID]) -> None:
    async with engine.begin() as connection:
        event_id = await connection.scalar(
            text(
                "SELECT event_id FROM outbox WHERE processed_at IS NULL "
                "ORDER BY available_at LIMIT 1 FOR UPDATE SKIP LOCKED"
            )
        )
        claimed.append(event_id)
        await hold.wait()  # keep the lock while the other worker claims


@pytest.mark.asyncio
async def test_two_workers_never_claim_the_same_event(role_engines, clean_outbox) -> None:
    """Task §10 item 8."""
    worker = role_engines["app_worker"]
    async with worker.begin() as connection:
        expected = {await insert_outbox(connection), await insert_outbox(connection)}
    hold, claimed = asyncio.Event(), []
    first = asyncio.create_task(claim_one(worker, hold, claimed))
    while not claimed:
        await asyncio.sleep(0.05)
    second = asyncio.create_task(claim_one(worker, hold, claimed))
    while len(claimed) < 2:
        await asyncio.sleep(0.05)
    hold.set()
    await asyncio.gather(first, second)
    assert set(claimed) == expected


@pytest.mark.asyncio
async def test_a_consumer_processes_an_event_once(role_engines, clean_outbox) -> None:
    async with role_engines["app_worker"].begin() as connection:
        event_id = await insert_outbox(connection)
        receipt = "INSERT INTO outbox_receipts (consumer, event_id) VALUES (:consumer, :e)"
        await connection.execute(text(receipt), {"consumer": "notifications", "e": event_id})
        await connection.execute(text(receipt), {"consumer": "grading.gpa", "e": event_id})
        await assert_violates(
            connection, receipt, {"consumer": "notifications", "e": event_id}, match=UNIQUE
        )


# --- notifications and idempotency ---------------------------------------------------------


@pytest.mark.asyncio
async def test_worker_inserts_notifications_but_cannot_read_them(role_engines) -> None:
    async with role_engines["app_migrator"].begin() as connection:
        user_id = await insert_user(connection, "notify@example.edu")
    try:
        async with role_engines["app_worker"].begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO notifications (id, user_id, type, payload) "
                    "VALUES (:id, :user, 'grade.published', '{\"course\": \"CS201\"}'::jsonb)"
                ),
                {"id": uuid7(), "user": user_id},
            )
        async with role_engines["app_worker"].connect() as connection:
            for statement in (
                "SELECT * FROM notifications",
                "UPDATE notifications SET read_at = now()",
            ):
                with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                    await connection.execute(text(statement))
                await connection.rollback()
        async with role_engines["app_api"].connect() as connection:
            assert (
                await connection.scalar(
                    text("SELECT count(*) FROM notifications WHERE user_id = :u"), {"u": user_id}
                )
                == 1
            )
    finally:
        async with role_engines["app_migrator"].begin() as connection:
            await connection.execute(
                text("DELETE FROM notifications WHERE user_id = :u"), {"u": user_id}
            )
            await connection.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})


@pytest.mark.asyncio
async def test_idempotency_key_rules(migrator_tx) -> None:
    """Task §10 item 10."""
    user_id = await insert_user(migrator_tx)
    insert = (
        "INSERT INTO idempotency_keys (id, user_id, key, endpoint, request_hash, response_status) "
        "VALUES (:id, :user, :key, 'POST /requests', :hash, :status)"
    )
    valid = {"user": user_id, "key": "abc-123", "hash": SHA, "status": None}
    key_id = uuid7()
    await migrator_tx.execute(text(insert), {"id": key_id, **valid})
    await assert_violates(migrator_tx, insert, {"id": uuid7(), **valid}, match=UNIQUE)
    other_user = await insert_user(migrator_tx, "other@example.edu")
    await migrator_tx.execute(text(insert), {**valid, "id": uuid7(), "user": other_user})
    for change in ({"key": ""}, {"hash": "nothex"}, {"status": 99}):
        await assert_violates(
            migrator_tx, insert, {**valid, "id": uuid7(), "key": "k2", **change}, match=CHECK
        )
    created, expires = (
        await migrator_tx.execute(
            text("SELECT created_at, expires_at FROM idempotency_keys WHERE id = :id"),
            {"id": key_id},
        )
    ).one()
    assert expires - created == timedelta(hours=24)


@pytest.mark.asyncio
async def test_worker_cleans_expired_keys_only(role_engines, clean_outbox) -> None:
    async with role_engines["app_migrator"].begin() as connection:
        user_id = await insert_user(connection, "outbox-keys@example.edu")
        await connection.execute(
            text(
                "INSERT INTO idempotency_keys (id, user_id, key, endpoint, request_hash, "
                "created_at, expires_at) VALUES (:id, :user, 'old', 'POST /requests', :hash, "
                "now() - interval '2 days', now() - interval '1 day')"
            ),
            {"id": uuid7(), "user": user_id, "hash": SHA},
        )
    async with role_engines["app_worker"].begin() as connection:
        deleted = await connection.execute(
            text("DELETE FROM idempotency_keys WHERE expires_at <= now()")
        )
        assert deleted.rowcount >= 1
    async with role_engines["app_worker"].connect() as connection:
        for statement in (
            "INSERT INTO idempotency_keys (id) VALUES (gen_random_uuid())",
            "UPDATE idempotency_keys SET response_status = 200",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()
