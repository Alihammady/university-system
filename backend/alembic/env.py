from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.db.base import Base
from app.modules import load_all_models
from app.modules.audit.models import AUDIT_PARTITION_NAME

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
database_url = os.environ.get("MIGRATOR_DATABASE_URL")
if not database_url:
    raise RuntimeError("MIGRATOR_DATABASE_URL must be set to run Alembic")
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
load_all_models()
target_metadata = Base.metadata


def include_name(name, type_, parent_names) -> bool:
    """Skip audit_log's monthly partitions: they are created at runtime, not by migrations."""
    return not (type_ == "table" and name and AUDIT_PARTITION_NAME.match(name))


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
