"""Async SQLAlchemy engine and session factory construction."""

from __future__ import annotations

import os
from collections.abc import Mapping

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DATABASE_URL_ENV = {
    "migrator": "MIGRATOR_DATABASE_URL",
    "api": "DATABASE_URL",
    "worker": "WORKER_DATABASE_URL",
    "readonly": "READONLY_DATABASE_URL",
}


def database_url(role: str, environ: Mapping[str, str] | None = None) -> str:
    """Read a connection URL for one of the explicitly configured database roles."""
    try:
        variable = DATABASE_URL_ENV[role]
    except KeyError as exc:
        raise ValueError(f"unknown database role: {role}") from exc
    values = os.environ if environ is None else environ
    value = values.get(variable)
    if not value:
        raise RuntimeError(f"{variable} must be set")
    return value


def create_database_engine(
    url: str | None = None, *, role: str = "api", **engine_options: object
) -> AsyncEngine:
    """Create an async engine without storing or logging credentials."""
    connection_url = url or database_url(role)
    engine_options.setdefault("pool_pre_ping", True)
    return create_async_engine(connection_url, **engine_options)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
