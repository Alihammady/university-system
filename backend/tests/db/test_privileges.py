"""Role attributes, ownership, DDL denial and function privileges (ADR-024)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.triggers import create_updated_at_trigger

RUNTIME_ROLES = ["app_api", "app_worker", "app_readonly"]
PERMISSION_DENIED = "permission denied|must be owner"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["app_migrator", *RUNTIME_ROLES])
async def test_roles_have_no_elevated_attributes(role: str, role_engines, engine_for) -> None:
    engine_for(role)  # skip when an optional role is not configured
    async with role_engines["app_migrator"].connect() as connection:
        row = (
            await connection.execute(
                text(
                    """
                    SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication
                    FROM pg_roles WHERE rolname = :role
                    """
                ),
                {"role": role},
            )
        ).one()
    assert not any(row), f"{role} has an elevated attribute: {row._asdict()}"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", RUNTIME_ROLES)
async def test_runtime_roles_own_no_objects(role: str, role_engines, engine_for) -> None:
    engine_for(role)
    async with role_engines["app_migrator"].connect() as connection:
        owned = (
            await connection.execute(
                text(
                    """
                    SELECT 'relation' AS kind, c.relname AS name FROM pg_class c
                        WHERE c.relowner = (SELECT oid FROM pg_roles WHERE rolname = :role)
                    UNION ALL
                    SELECT 'schema', n.nspname FROM pg_namespace n
                        WHERE n.nspowner = (SELECT oid FROM pg_roles WHERE rolname = :role)
                    UNION ALL
                    SELECT 'function', p.proname FROM pg_proc p
                        WHERE p.proowner = (SELECT oid FROM pg_roles WHERE rolname = :role)
                    UNION ALL
                    SELECT 'type', t.typname FROM pg_type t
                        WHERE t.typowner = (SELECT oid FROM pg_roles WHERE rolname = :role)
                    """
                ),
                {"role": role},
            )
        ).all()
    assert owned == []


@pytest.mark.asyncio
@pytest.mark.parametrize("role", RUNTIME_ROLES)
@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE app.runtime_ddl_probe (id integer)",
        "CREATE TABLE public.runtime_ddl_probe (id integer)",
        "CREATE SCHEMA runtime_ddl_probe",
        "CREATE TEMP TABLE runtime_ddl_probe (id integer)",
        "CREATE FUNCTION public.runtime_ddl_probe() RETURNS int LANGUAGE sql AS 'SELECT 1'",
    ],
)
async def test_runtime_roles_cannot_create_objects(role: str, statement: str, engine_for) -> None:
    async with engine_for(role).connect() as connection:
        with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
            await connection.execute(text(statement))
        await connection.rollback()


@pytest.mark.asyncio
async def test_new_functions_are_not_executable_by_public(role_engines) -> None:
    """Default privileges strip PUBLIC EXECUTE from functions app_migrator creates (M1)."""
    async with role_engines["app_migrator"].connect() as connection:
        transaction = await connection.begin()
        try:
            await connection.execute(
                text(
                    "CREATE FUNCTION app.default_acl_probe() RETURNS int LANGUAGE sql AS 'SELECT 1'"
                )
            )
            row = (
                await connection.execute(
                    text(
                        """
                        SELECT
                            has_function_privilege('app_api', p.oid, 'EXECUTE') AS api,
                            has_function_privilege('app_worker', p.oid, 'EXECUTE') AS worker,
                            EXISTS (
                                SELECT 1 FROM aclexplode(p.proacl) acl WHERE acl.grantee = 0
                            ) AS public_grant
                        FROM pg_proc p
                        WHERE p.oid = 'app.default_acl_probe()'::regprocedure
                        """
                    )
                )
            ).one()
        finally:
            await transaction.rollback()
    assert row.api is False
    assert row.worker is False
    assert row.public_grant is False


@pytest.mark.asyncio
async def test_foundation_functions_have_no_public_execute(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        rows = (
            await connection.execute(
                text(
                    """
                    SELECT p.proname,
                           EXISTS (
                               SELECT 1 FROM aclexplode(p.proacl) acl WHERE acl.grantee = 0
                           ) AS public_grant,
                           p.proacl IS NULL AS default_acl
                    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                    WHERE n.nspname = 'app'
                    """
                )
            )
        ).all()
    # Every function in the app schema, including those later migrations add, must be covered.
    assert {"current_user_id", "has_role", "set_updated_at"} <= {row.proname for row in rows}
    for row in rows:
        assert not row.default_acl, f"{row.proname} still has the default (PUBLIC) ACL"
        assert not row.public_grant, f"{row.proname} is executable by PUBLIC"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", RUNTIME_ROLES)
async def test_runtime_roles_cannot_call_the_trigger_function(
    role: str, role_engines, engine_for
) -> None:
    engine_for(role)
    async with role_engines["app_migrator"].connect() as connection:
        allowed = await connection.scalar(
            text("SELECT has_function_privilege(:role, 'app.set_updated_at()', 'EXECUTE')"),
            {"role": role},
        )
    assert allowed is False


@pytest.mark.asyncio
async def test_updated_at_trigger_works_with_column_limited_worker_grants(role_engines) -> None:
    """The worker can update a column it is granted, and the trigger still bumps updated_at (M2)."""
    migrator = role_engines["app_migrator"]
    worker = role_engines["app_worker"]
    old = datetime(2000, 1, 1, tzinfo=UTC)
    async with migrator.begin() as connection:
        await connection.execute(text("DROP TABLE IF EXISTS app.updated_at_probe"))
        await connection.execute(
            text(
                """
                CREATE TABLE app.updated_at_probe (
                    id integer PRIMARY KEY,
                    title text NOT NULL,
                    scan_status text NOT NULL,
                    updated_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
        )
        await connection.execute(text(create_updated_at_trigger("app.updated_at_probe")))
        await connection.execute(
            text("GRANT SELECT, UPDATE (scan_status) ON app.updated_at_probe TO app_worker")
        )
        await connection.execute(
            text("INSERT INTO app.updated_at_probe VALUES (1, 'probe', 'scan_pending', :old)"),
            {"old": old},
        )
    try:
        async with worker.begin() as connection:
            await connection.execute(
                text("UPDATE app.updated_at_probe SET scan_status = 'clean' WHERE id = 1")
            )
            row = (
                await connection.execute(
                    text("SELECT scan_status, updated_at FROM app.updated_at_probe WHERE id = 1")
                )
            ).one()
        assert row.scan_status == "clean"
        assert row.updated_at > old

        for statement in (
            "UPDATE app.updated_at_probe SET updated_at = now() WHERE id = 1",
            "UPDATE app.updated_at_probe SET title = 'changed' WHERE id = 1",
            "DELETE FROM app.updated_at_probe WHERE id = 1",
        ):
            async with worker.connect() as connection:
                with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                    await connection.execute(text(statement))
                await connection.rollback()
    finally:
        async with migrator.begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS app.updated_at_probe"))
