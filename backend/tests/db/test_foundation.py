from __future__ import annotations

from uuid import RFC_4122

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7


def test_uuid7_uses_rfc_version_and_variant_bits() -> None:
    value = uuid7()
    assert value.version == 7
    assert value.variant == RFC_4122
    timestamp_ms = value.int >> 80
    assert timestamp_ms > 1_700_000_000_000


@pytest.mark.asyncio
async def test_extensions_are_installed(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        result = await connection.execute(
            text("SELECT extname FROM pg_extension WHERE extname = ANY(:names)"),
            {"names": ["vector", "citext", "pgcrypto"]},
        )
        assert {row.extname for row in result} == {"vector", "citext", "pgcrypto"}


@pytest.mark.asyncio
async def test_migrator_is_not_superuser_or_bypassrls(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        result = await connection.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        role = result.one()
        assert role.rolsuper is False
        assert role.rolbypassrls is False


@pytest.mark.asyncio
async def test_runtime_roles_are_non_privileged_and_do_not_own_objects(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        result = await connection.execute(
            text(
                """
                SELECT rolname, rolsuper, rolbypassrls,
                       EXISTS (
                           SELECT 1 FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE c.relowner = r.oid
                             AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                       ) AS owns_application_objects
                FROM pg_roles r
                WHERE rolname = ANY(:roles)
                """
            ),
            {"roles": ["app_api", "app_worker", "app_readonly"]},
        )
        rows = list(result)
        assert {row.rolname for row in rows} == {"app_api", "app_worker", "app_readonly"}
        assert all(not row.rolsuper and not row.rolbypassrls for row in rows)
        assert all(not row.owns_application_objects for row in rows)


@pytest.mark.asyncio
async def test_test_harness_can_connect_as_each_role(role_engines) -> None:
    for role, engine in role_engines.items():
        async with engine.connect() as connection:
            current_role = await connection.scalar(text("SELECT current_user"))
            assert current_role == role


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["app_api", "app_worker", "app_readonly"])
async def test_runtime_roles_cannot_create_schema_objects(role: str, role_engines) -> None:
    async with role_engines[role].begin() as connection:
        with pytest.raises(DBAPIError, match="permission denied|must be owner"):
            await connection.execute(text("CREATE TABLE app.runtime_ddl_probe (id integer)"))
