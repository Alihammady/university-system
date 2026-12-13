from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.db.context import RLSContext, set_rls_context


@pytest.mark.asyncio
async def test_rls_context_is_transaction_local(role_engines) -> None:
    session_factory = async_sessionmaker(role_engines["app_api"], expire_on_commit=False)
    expected_user = UUID("12345678-1234-5678-1234-567812345678")

    async with session_factory() as session:
        async with session.begin():
            await set_rls_context(
                session,
                RLSContext(
                    user_id=expected_user,
                    roles=("student", "registrar"),
                    actor_kind="agent_assisted",
                    request_id="request-test",
                    agent_task_id="task-test",
                ),
            )
            values = await session.execute(
                text(
                    """
                    SELECT app.current_user_id() AS user_id,
                           app.has_role('student') AS has_student,
                           app.has_role('admin') AS has_admin,
                           current_setting('app.actor_kind', true) AS actor_kind,
                           current_setting('app.request_id', true) AS request_id,
                           current_setting('app.agent_task_id', true) AS task_id
                    """
                )
            )
            row = values.one()
            assert row.user_id == expected_user
            assert row.has_student is True
            assert row.has_admin is False
            assert row.actor_kind == "agent_assisted"
            assert row.request_id == "request-test"
            assert row.task_id == "task-test"

        async with session.begin():
            cleared = await session.execute(
                text(
                    """
                    SELECT current_setting('app.current_user_id', true) AS user_id,
                           current_setting('app.current_roles', true) AS roles,
                           current_setting('app.actor_kind', true) AS actor_kind
                    """
                )
            )
            row = cleared.one()
            assert row.user_id in (None, "")
            assert row.roles in (None, "")
            assert row.actor_kind in (None, "")


def test_rls_context_rejects_ambiguous_role_codes() -> None:
    with pytest.raises(ValueError, match="role codes"):
        RLSContext(roles=("student,admin",))
