"""AI platform, metering and policy search (Phase 3 PR 7): task §10 items 11, 12 and 16."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7
from app.modules.academics.policies import SAMPLE_POLICIES
from app.modules.ai_platform.defaults import AI_SETTINGS
from app.modules.ai_platform.models import PROPOSAL_OPERATIONS
from tests.conftest import assert_violates
from tests.db.test_identity import insert_user

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"


async def insert_proposal(
    connection,
    user_id: UUID,
    *,
    task_id: UUID | None = None,
    operation: str = "enrollment.add",
    target_id: UUID | None = None,
    status: str = "pending",
    stale: bool = False,
) -> UUID:
    proposal_id = uuid7()
    created = datetime.now(UTC) - timedelta(hours=2 if stale else 0, seconds=1)
    await connection.execute(
        text(
            "INSERT INTO ai_proposals (id, user_id, agent, operation, payload, target_type, "
            "target_id, task_id, status, created_at, expires_at, confirmed_at, decided_at) "
            "VALUES (:id, :user, 'student_agent', :operation, '{}'::jsonb, 'section', :target, "
            ":task, :status, :created, :expires, :confirmed, :decided)"
        ),
        {
            "id": proposal_id,
            "user": user_id,
            "operation": operation,
            "target": target_id,
            "task": task_id or uuid7(),
            "status": status,
            "created": created,
            "expires": created + timedelta(minutes=30),
            "confirmed": created if status == "confirmed" else None,
            "decided": created if status in ("confirmed", "rejected") else None,
        },
    )
    return proposal_id


# --- proposals (item 11) --------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "operation",
    [
        "grade.publish",
        "grade.submit",
        "approval.approve",
        "role.grant_privileged",
        "ai_settings.change_limits",
        "audit.read",
        "submission.read",
        "quiz.answers",
    ],
)
async def test_unsafe_operations_cannot_be_proposed(migrator_tx, operation: str) -> None:
    user_id = await insert_user(migrator_tx)
    await assert_violates(
        migrator_tx,
        "INSERT INTO ai_proposals (id, user_id, agent, operation, payload, task_id) "
        "VALUES (:id, :user, 'student_agent', :operation, '{}'::jsonb, :task)",
        {"id": uuid7(), "user": user_id, "operation": operation, "task": uuid7()},
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_every_catalogued_operation_can_be_proposed(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    for operation in PROPOSAL_OPERATIONS:
        await insert_proposal(migrator_tx, user_id, operation=operation)
    assert len(PROPOSAL_OPERATIONS) == 11


@pytest.mark.asyncio
async def test_one_pending_proposal_per_target_per_task(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    task, target = uuid7(), uuid7()
    first = await insert_proposal(migrator_tx, user_id, task_id=task, target_id=target)
    with pytest.raises(DBAPIError, match=UNIQUE):
        async with migrator_tx.begin_nested():
            await insert_proposal(migrator_tx, user_id, task_id=task, target_id=target)
    # NULL targets count as the same target (NULLS NOT DISTINCT).
    await insert_proposal(migrator_tx, user_id, task_id=task)
    with pytest.raises(DBAPIError, match=UNIQUE):
        async with migrator_tx.begin_nested():
            await insert_proposal(migrator_tx, user_id, task_id=task)
    # Another task, or a decided proposal, does not block a new pending one.
    await insert_proposal(migrator_tx, user_id, target_id=target)
    await migrator_tx.execute(
        text("UPDATE ai_proposals SET status = 'rejected', decided_at = now() WHERE id = :id"),
        {"id": first},
    )
    await insert_proposal(migrator_tx, user_id, task_id=task, target_id=target)


@pytest.mark.asyncio
async def test_proposal_defaults_and_status_rules(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    proposal_id = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO ai_proposals (id, user_id, agent, operation, payload, task_id) "
            "VALUES (:id, :user, 'instructor_agent', 'grade.draft_scores', '{}'::jsonb, :task)"
        ),
        {"id": proposal_id, "user": user_id, "task": uuid7()},
    )
    created, expires = (
        await migrator_tx.execute(
            text("SELECT created_at, expires_at FROM ai_proposals WHERE id = :id"),
            {"id": proposal_id},
        )
    ).one()
    assert expires - created == timedelta(minutes=30)
    for assignment in (
        "status = 'confirmed'",  # needs confirmed_at and decided_at
        "status = 'confirmed', decided_at = now()",
        "status = 'rejected'",
        "status = 'applied'",
        "agent = 'advisor_agent'",
        "payload = '[]'::jsonb",
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE ai_proposals SET {assignment} WHERE id = :id",
            {"id": proposal_id},
            match=CHECK,
        )


# --- conversations, messages, actions --------------------------------------------------------


@pytest.mark.asyncio
async def test_conversation_message_and_action_rules(migrator_tx, reference_data) -> None:
    user_id = await insert_user(migrator_tx)
    conversation = uuid7()
    await migrator_tx.execute(
        text(
            "INSERT INTO agent_conversations (id, user_id, role_context, locale) "
            "VALUES (:id, :user, 'student', 'ar')"
        ),
        {"id": conversation, "user": user_id},
    )
    for assignment, match in (
        ("status = 'ended'", CHECK),
        ("locale = 'fr'", CHECK),
        ("role_context = 'advisor'", "foreign key"),
    ):
        await assert_violates(
            migrator_tx,
            f"UPDATE agent_conversations SET {assignment} WHERE id = :id",
            {"id": conversation},
            match=match,
        )
    message = (
        "INSERT INTO agent_messages (id, conversation_id, sender, content, citations) "
        "VALUES (:id, :conversation, :sender, 'Hello', CAST(:citations AS jsonb))"
    )
    await migrator_tx.execute(
        text(message),
        {"id": uuid7(), "conversation": conversation, "sender": "user", "citations": "[]"},
    )
    for change in ({"sender": "system"}, {"citations": "{}"}):
        await assert_violates(
            migrator_tx,
            message,
            {"id": uuid7(), "conversation": conversation, "sender": "agent", "citations": "[]",
             **change},
            match=CHECK,
        )  # fmt: skip
    action = (
        "INSERT INTO agent_actions (id, task_id, conversation_id, user_id, active_role, agent, "
        "tool, result_status, retry_count, latency_ms) VALUES (:id, :task, :conversation, :user, "
        "'student', :agent, :tool, :result, :retries, :latency)"
    )
    valid = {
        "task": uuid7(),
        "conversation": conversation,
        "user": user_id,
        "agent": "student_agent",
        "tool": "get_my_grades",
        "result": "ok",
        "retries": 0,
        "latency": 120,
    }
    await migrator_tx.execute(text(action), {"id": uuid7(), **valid})
    for change in (
        {"agent": "advisor_agent"},
        {"tool": "Get Grades"},
        {"result": "maybe"},
        {"retries": -1},
        {"latency": -5},
    ):
        await assert_violates(migrator_tx, action, {**valid, "id": uuid7(), **change}, match=CHECK)


# --- metering (item 11) --------------------------------------------------------------------


async def insert_usage(connection, agent: str, user_id: UUID | None, cost: str, at: datetime):
    await connection.execute(
        text(
            "INSERT INTO llm_usage (id, occurred_at, agent, user_id, feature, provider, model, "
            "input_tokens, output_tokens, cached_tokens, est_cost_usd) VALUES (:id, :at, :agent, "
            ":user, 'chat', 'mock', 'mock', 100, 50, 10, :cost)"
        ),
        {"id": uuid7(), "at": at, "agent": agent, "user": user_id, "cost": Decimal(cost)},
    )


@pytest.mark.asyncio
async def test_llm_usage_rejects_negative_tokens_and_cost(migrator_tx) -> None:
    for column in ("input_tokens", "output_tokens", "cached_tokens", "est_cost_usd"):
        await assert_violates(
            migrator_tx,
            "INSERT INTO llm_usage (id, agent, feature, provider, model, "
            f"{column}) VALUES (:id, 'manager', 'chat', 'mock', 'mock', -1)",
            {"id": uuid7()},
            match=CHECK,
        )


@pytest.mark.asyncio
async def test_spend_function_totals_by_agent_user_and_period(migrator_tx) -> None:
    alice, bob = (
        await insert_user(migrator_tx, "alice@x.edu"),
        await insert_user(migrator_tx, "bob@x.edu"),
    )
    period = datetime(2031, 3, 1, tzinfo=UTC)
    rows = (
        ("student_agent", alice, "0.010000", period + timedelta(days=1)),
        ("student_agent", alice, "0.005000", period + timedelta(days=2)),
        ("manager", alice, "0.001000", period + timedelta(days=2)),
        ("instructor_agent", bob, "0.020000", period + timedelta(days=3)),
        ("manager", None, "0.002500", period + timedelta(days=4)),  # system classification
        ("student_agent", alice, "9.000000", period - timedelta(seconds=1)),  # before the period
        ("student_agent", bob, "9.000000", period + timedelta(days=31)),  # after the period
    )
    for agent, user, cost, at in rows:
        await insert_usage(migrator_tx, agent, user, cost, at)
    result = (
        await migrator_tx.execute(
            text("SELECT * FROM app.llm_spend(:start, :end)"),
            {"start": period, "end": period + timedelta(days=31)},
        )
    ).all()
    by_agent = {r.agent: r.est_cost_usd for r in result if r.scope == "agent"}
    by_user = {r.user_id: r.est_cost_usd for r in result if r.scope == "user"}
    (total,) = [r for r in result if r.scope == "total"]
    assert by_agent == {
        "student_agent": Decimal("0.015"),
        "manager": Decimal("0.0035"),
        "instructor_agent": Decimal("0.02"),
    }
    assert by_user == {alice: Decimal("0.016"), bob: Decimal("0.02"), None: Decimal("0.0025")}
    assert total.est_cost_usd == Decimal("0.0385")
    assert (total.calls, total.input_tokens, total.output_tokens) == (5, 500, 250)
    empty = (
        await migrator_tx.execute(
            text("SELECT scope, calls, est_cost_usd FROM app.llm_spend(:s, :s)"), {"s": period}
        )
    ).all()
    assert [tuple(r) for r in empty] == [("total", 0, 0)]


# --- policy search (item 12) ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_policy_keyword_search_finds_arabic_and_english(migrator_tx, reference_data) -> None:
    search = text(
        "SELECT d.title_en, c.language FROM policy_chunks c "
        "JOIN policy_documents d ON d.id = c.document_id "
        "WHERE c.content_tsv @@ plainto_tsquery('simple', :q)"
    )
    english = (await migrator_tx.execute(search, {"q": "prerequisite waiver"})).all()
    arabic = (await migrator_tx.execute(search, {"q": "الانسحاب"})).all()
    assert [tuple(r) for r in english] == [("Prerequisite policy", "en")]
    assert ("Course withdrawal policy", "ar") in {tuple(r) for r in arabic}
    assert all(language == "ar" for _, language in arabic)
    indexes = " ".join(
        (
            await migrator_tx.execute(
                text("SELECT indexdef FROM pg_indexes WHERE tablename = 'policy_chunks'")
            )
        ).scalars()
    )
    assert "USING hnsw (embedding vector_cosine_ops)" in indexes
    assert "USING gin (content_tsv)" in indexes


@pytest.mark.asyncio
async def test_sample_policies_are_labelled_synthetic(migrator_tx, reference_data) -> None:
    rows = (
        await migrator_tx.execute(
            text(
                "SELECT c.language, c.content, c.embedding IS NULL AS no_embedding "
                "FROM policy_chunks c JOIN policy_documents d ON d.id = c.document_id "
                "WHERE d.version = 'synthetic-1'"
            )
        )
    ).all()
    assert len(rows) == 2 * len(SAMPLE_POLICIES)
    assert all(r.no_embedding for r in rows)
    assert all(r.content.startswith("Synthetic sample policy.") for r in rows if r.language == "en")
    assert all(r.content.startswith("سياسة نموذجية تجريبية.") for r in rows if r.language == "ar")


# --- AI settings seed ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ai_settings_seed_keeps_ai_off_and_mock(migrator_tx, reference_data) -> None:
    settings = dict(
        (await migrator_tx.execute(text("SELECT key, value FROM ai_settings"))).tuples().all()
    )
    assert settings.keys() == {key for key, _, _ in AI_SETTINGS}
    assert settings["ai.enabled"] is False
    assert all(v is False for k, v in settings.items() if k.startswith("ai.roles."))
    agents = {k: v for k, v in settings.items() if k.startswith("ai.agents.")}
    assert len(agents) == 5
    assert all(p["provider"] == "mock" and p["enabled"] is False for p in agents.values())
    limits = settings["ai.limits"]
    assert limits["global_monthly_usd"] == limits["agent_monthly_usd"] == 0
    assert limits["user_daily_usd"] == 0
    assert settings["ai.kill_switch.auto"] == {"enabled": True, "events": 5, "window_minutes": 10}
    assert settings["ai.prices"] == {} and settings["ai.tools.disabled"] == []


# --- worker limits (item 16) ---------------------------------------------------------------


@dataclass(frozen=True)
class Proposals:
    stale: UUID
    fresh: UUID
    confirmed: UUID


@pytest.fixture
async def committed_proposals(role_engines) -> AsyncIterator[Proposals]:
    engine = role_engines["app_migrator"]
    async with engine.begin() as connection:
        user_id = await insert_user(connection, "proposal-user@example.edu")
        proposals = Proposals(
            stale=await insert_proposal(connection, user_id, stale=True),
            fresh=await insert_proposal(connection, user_id),
            confirmed=await insert_proposal(connection, user_id, status="confirmed", stale=True),
        )
    try:
        yield proposals
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM ai_proposals WHERE user_id = :u"), {"u": user_id}
            )
            await connection.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})


async def worker_update(engine, assignment: str, proposal_id: UUID) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            text(f"UPDATE ai_proposals SET {assignment} WHERE id = :id"), {"id": proposal_id}
        )


@pytest.mark.asyncio
async def test_worker_can_expire_a_stale_pending_proposal(
    role_engines, committed_proposals
) -> None:
    await worker_update(role_engines["app_worker"], "status = 'expired'", committed_proposals.stale)
    async with role_engines["app_worker"].connect() as connection:
        status = await connection.scalar(
            text("SELECT status FROM ai_proposals WHERE id = :id"),
            {"id": committed_proposals.stale},
        )
    assert status == "expired"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "assignment", "match"),
    [
        ("fresh", "status = 'expired'", "may only expire"),
        ("stale", "status = 'confirmed'", "may only expire"),
        ("stale", "status = 'rejected'", "may only expire"),
        ("confirmed", "status = 'expired'", "may only expire"),
        ("stale", "decided_at = now()", PERMISSION_DENIED),
        ("stale", "status = 'expired', error_code = 'x'", PERMISSION_DENIED),
    ],
)
async def test_worker_cannot_confirm_or_change_proposals(
    role_engines, committed_proposals, target: str, assignment: str, match: str
) -> None:
    with pytest.raises(DBAPIError, match=match):
        await worker_update(
            role_engines["app_worker"], assignment, getattr(committed_proposals, target)
        )


@pytest.mark.asyncio
async def test_worker_reads_ai_settings_but_writes_nothing(role_engines) -> None:
    async with role_engines["app_worker"].connect() as connection:
        await connection.execute(text("SELECT key, value FROM ai_settings"))
        await connection.rollback()
        for statement in (
            "UPDATE ai_settings SET value = 'true'::jsonb WHERE key = 'ai.enabled'",
            "INSERT INTO ai_settings (key, value) VALUES ('ai.x', '1'::jsonb)",
            "DELETE FROM ai_settings",
            "INSERT INTO llm_usage (id) VALUES (gen_random_uuid())",
            "SELECT * FROM llm_usage",
            "UPDATE llm_usage SET est_cost_usd = 0",
            "SELECT * FROM agent_messages",
            "SELECT app.llm_spend(now(), now())",
            "INSERT INTO ai_proposals (id) VALUES (gen_random_uuid())",
            "DELETE FROM ai_proposals",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_llm_usage_is_append_only_for_the_api(role_engines) -> None:
    async with role_engines["app_api"].connect() as connection:
        for statement in ("UPDATE llm_usage SET est_cost_usd = 0", "DELETE FROM llm_usage"):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()
        rows = (
            await connection.execute(text("SELECT scope FROM app.llm_spend(now(), now())"))
        ).scalars()
        assert list(rows) == ["total"]
