from __future__ import annotations

import pytest
from sqlalchemy import text

EXTENSIONS = {"vector", "citext", "pgcrypto"}


async def installed_extensions(engine) -> set[str]:
    async with engine.connect() as connection:
        result = await connection.execute(
            text("SELECT extname FROM pg_extension WHERE extname = ANY(:names)"),
            {"names": sorted(EXTENSIONS)},
        )
        return {row.extname for row in result}


@pytest.mark.asyncio
async def test_extensions_are_installed(role_engines) -> None:
    assert await installed_extensions(role_engines["app_migrator"]) == EXTENSIONS


@pytest.mark.asyncio
async def test_migration_creates_trusted_extensions_from_scratch(role_engines, run_alembic) -> None:
    """Downgrade keeps extensions, so drop the trusted ones and prove the migration recreates them.

    ``vector`` is not trusted in PostgreSQL 16 and is installed by the privileged bootstrap, so it
    is expected to remain installed throughout.
    """
    migrator = role_engines["app_migrator"]
    run_alembic("downgrade", "base")
    async with migrator.begin() as connection:
        await connection.execute(text("DROP EXTENSION IF EXISTS citext"))
        await connection.execute(text("DROP EXTENSION IF EXISTS pgcrypto"))
    assert await installed_extensions(migrator) == {"vector"}

    run_alembic("upgrade", "head")
    assert await installed_extensions(migrator) == EXTENSIONS


@pytest.mark.asyncio
async def test_test_harness_can_connect_as_each_role(role_engines) -> None:
    assert {"app_migrator", "app_api", "app_worker"} <= set(role_engines)
    for role, engine in role_engines.items():
        async with engine.connect() as connection:
            current_role = await connection.scalar(text("SELECT current_user"))
            assert current_role == role


@pytest.mark.asyncio
async def test_tests_run_against_the_test_database(role_engines) -> None:
    for engine in role_engines.values():
        async with engine.connect() as connection:
            database = await connection.scalar(text("SELECT current_database()"))
            assert database.endswith("_test")
