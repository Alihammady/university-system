from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
load_dotenv(REPO_ROOT / ".env")

ROLE_URL_VARIABLES = {
    "app_migrator": "MIGRATOR_DATABASE_URL",
    "app_api": "DATABASE_URL",
    "app_worker": "WORKER_DATABASE_URL",
    "app_readonly": "READONLY_DATABASE_URL",
}


def required_database_urls() -> dict[str, str]:
    missing = [name for name in ROLE_URL_VARIABLES.values() if not os.environ.get(name)]
    if missing:
        pytest.fail(
            f"database integration tests require these environment values: {', '.join(missing)}"
        )
    return {role: os.environ[name] for role, name in ROLE_URL_VARIABLES.items()}


@pytest.fixture(scope="session")
def database_urls() -> dict[str, str]:
    return required_database_urls()


@pytest.fixture(scope="session", autouse=True)
def migration_round_trip(database_urls: dict[str, str]) -> None:
    """Exercise upgrade, downgrade, and re-upgrade on the configured test database."""
    commands = [
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        [sys.executable, "-m", "alembic", "downgrade", "base"],
        [sys.executable, "-m", "alembic", "upgrade", "head"],
    ]
    for command in commands:
        subprocess.run(command, cwd=BACKEND_DIR, check=True, env=os.environ.copy())


@pytest.fixture
async def role_engines(database_urls: dict[str, str]):
    engines: dict[str, AsyncEngine] = {
        role: create_async_engine(url, pool_pre_ping=True) for role, url in database_urls.items()
    }
    try:
        yield engines
    finally:
        for engine in engines.values():
            await engine.dispose()
