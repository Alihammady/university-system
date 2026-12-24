from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.modules import load_all_models

# ORM sessions resolve foreign keys across modules (for example created_by -> users.id).
load_all_models()

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
load_dotenv(REPO_ROOT / ".env")

REQUIRED_ROLE_URL_VARIABLES = {
    "app_migrator": "MIGRATOR_DATABASE_URL",
    "app_api": "DATABASE_URL",
    "app_worker": "WORKER_DATABASE_URL",
}
OPTIONAL_ROLE_URL_VARIABLES = {
    "app_readonly": "READONLY_DATABASE_URL",
}
ROLE_URL_VARIABLES = {**REQUIRED_ROLE_URL_VARIABLES, **OPTIONAL_ROLE_URL_VARIABLES}


def resolve_test_database_name(migrator_url: str) -> str:
    """Name of the database the tests may use. It must end in ``_test``.

    The tests downgrade the schema to base, so they must never touch the development database.
    ``TEST_DATABASE_NAME`` overrides the default ``<development database>_test``.
    """
    development_name = make_url(migrator_url).database or ""
    name = os.environ.get("TEST_DATABASE_NAME") or f"{development_name}_test"
    if not name.endswith("_test") or name == development_name:
        pytest.exit(
            f"refusing to run database tests against {name!r}: the test database name must end "
            "with '_test' and differ from the development database",
            returncode=2,
        )
    return name


def resolve_test_database_urls() -> dict[str, str]:
    missing = [name for name in REQUIRED_ROLE_URL_VARIABLES.values() if not os.environ.get(name)]
    if missing:
        pytest.fail(
            f"database integration tests require these environment values: {', '.join(missing)}"
        )
    name = resolve_test_database_name(os.environ["MIGRATOR_DATABASE_URL"])
    urls: dict[str, str] = {}
    for role, variable in ROLE_URL_VARIABLES.items():
        value = os.environ.get(variable)
        if value:
            urls[role] = make_url(value).set(database=name).render_as_string(hide_password=False)
    return urls


def alembic_environment(urls: dict[str, str]) -> dict[str, str]:
    """Process environment for Alembic that points every URL at the test database."""
    environment = os.environ.copy()
    for role, variable in ROLE_URL_VARIABLES.items():
        if role in urls:
            environment[variable] = urls[role]
    return environment


@pytest.fixture(scope="session")
def database_urls() -> dict[str, str]:
    return resolve_test_database_urls()


@pytest.fixture(scope="session")
def run_alembic(database_urls: dict[str, str]):
    environment = alembic_environment(database_urls)

    def run(*arguments: str) -> None:
        subprocess.run(
            [sys.executable, "-m", "alembic", *arguments],
            cwd=BACKEND_DIR,
            check=True,
            env=environment,
        )

    return run


@pytest.fixture(scope="session")
def migrated_database(run_alembic) -> None:
    """Exercise upgrade, downgrade, and re-upgrade on the test database."""
    run_alembic("upgrade", "head")
    run_alembic("downgrade", "base")
    run_alembic("upgrade", "head")


@pytest.fixture
async def role_engines(database_urls: dict[str, str], migrated_database):
    engines: dict[str, AsyncEngine] = {
        role: create_async_engine(url, pool_pre_ping=True) for role, url in database_urls.items()
    }
    try:
        yield engines
    finally:
        for engine in engines.values():
            await engine.dispose()


@pytest.fixture
def engine_for(role_engines: dict[str, AsyncEngine]):
    """Return the engine for a role, skipping the test when an optional role is not configured."""

    def get(role: str) -> AsyncEngine:
        if role not in role_engines:
            pytest.skip(f"{role} is optional and {ROLE_URL_VARIABLES[role]} is not configured")
        return role_engines[role]

    return get


@pytest.fixture
async def reference_data(role_engines: dict[str, AsyncEngine]) -> None:
    """Load the reference seed (idempotent) into the test database."""
    from app.seed.reference import seed_reference

    async with role_engines["app_migrator"].begin() as connection:
        await seed_reference(connection)


@pytest.fixture
async def migrator_tx(role_engines: dict[str, AsyncEngine]):
    """A migrator connection inside a transaction that is always rolled back."""
    async with role_engines["app_migrator"].connect() as connection:
        transaction = await connection.begin()
        try:
            yield connection
        finally:
            await transaction.rollback()


async def assert_violates(connection, statement: str, params: dict | None = None, *, match: str):
    """Run ``statement`` in a savepoint and assert it fails with an error matching ``match``."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    savepoint = await connection.begin_nested()
    try:
        with pytest.raises(DBAPIError, match=match):
            await connection.execute(text(statement), params or {})
    finally:
        if savepoint.is_active:
            await savepoint.rollback()
