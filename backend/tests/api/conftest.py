"""Core API tests: the real FastAPI app, as ``app_api``, over the seeded synthetic university.

The data is committed (the API commits its own transactions), so the module fixture resets the
test database to an empty migrated schema afterwards; the database tests that follow start clean.
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.db.engine import create_session_factory

PASSWORD = "api-test-password"


@pytest.fixture(scope="module")
async def seeded(database_urls, migrated_database, run_alembic):
    import os

    from app.seed.reference import seed_reference
    from app.seed.synthetic import seed_synthetic

    previous = os.environ.get("SEED_USER_PASSWORD")
    os.environ["SEED_USER_PASSWORD"] = PASSWORD
    migrator = create_async_engine(database_urls["app_migrator"])
    try:
        async with migrator.begin() as connection:
            await seed_reference(connection)
            await seed_synthetic(connection)
            # The seeded window is fixed in calendar time; keep it open whenever the tests run.
            await connection.execute(
                text(
                    "UPDATE registration_windows SET opens_at = now() - interval '1 day',"
                    " closes_at = now() + interval '30 days'"
                )
            )
    finally:
        await migrator.dispose()
        if previous is None:
            os.environ.pop("SEED_USER_PASSWORD", None)
        else:
            os.environ["SEED_USER_PASSWORD"] = previous
    yield
    run_alembic("downgrade", "base")
    run_alembic("upgrade", "head")


@pytest.fixture
async def api(database_urls, seeded):
    """Return ``login(email) -> httpx.AsyncClient`` bound to a fresh app instance."""
    from app.main import create_app

    engine = create_async_engine(database_urls["app_api"])
    app = create_app(engine=engine)
    app.state.engine = engine  # ASGITransport does not run the lifespan
    app.state.session_factory = create_session_factory(engine)
    clients: list[httpx.AsyncClient] = []

    def client() -> httpx.AsyncClient:
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver/api/v1"
        )
        clients.append(c)
        return c

    async def login(username: str, password: str = PASSWORD) -> httpx.AsyncClient:
        c = client()
        response = await c.post(
            "/auth/login", json={"email": f"{username}@example.edu", "password": password}
        )
        assert response.status_code == 200, response.text
        return c

    login.anonymous = client  # type: ignore[attr-defined]
    try:
        yield login
    finally:
        for c in clients:
            await c.aclose()
        await engine.dispose()
