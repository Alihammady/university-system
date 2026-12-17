"""Load the synthetic university (ml/data/synthetic) into the database (task §8.1, §8.5).

Runs as ``app_migrator`` after the reference seed, inside the caller's transaction. Idempotent:
if the synthetic data is already present (its fixture Registrar exists) nothing is added.
Rows are inserted with batched multi-row INSERTs (COPY is refused on tables with forced RLS).

Fixture users (``FIXTURE_USERS``, matching agents/evals) get a password only when
``SEED_USER_PASSWORD`` is set; it is hashed with Argon2id and never stored in the repository.
Every other synthetic user has no password and cannot log in.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db.base import Base
from app.modules import load_all_models

GENERATOR_PATH = Path(__file__).resolve().parents[3] / "ml" / "data" / "synthetic"
PACKAGE_NAME = "university_synthetic"
BATCH_SIZE = 2000
MARKER_EMAIL = "reg_main@example.edu"
PASSWORD_VARIABLE = "SEED_USER_PASSWORD"


def load_generator() -> ModuleType:
    """Import ml/data/synthetic as a package without changing ``sys.path``."""
    if PACKAGE_NAME in sys.modules:
        return sys.modules[PACKAGE_NAME]
    spec = importlib.util.spec_from_file_location(
        PACKAGE_NAME,
        GENERATOR_PATH / "__init__.py",
        submodule_search_locations=[str(GENERATOR_PATH)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"synthetic generator not found at {GENERATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE_NAME] = module
    spec.loader.exec_module(module)
    return module


async def _insert(connection: AsyncConnection, table: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    statement = Base.metadata.tables[table].insert()
    for start in range(0, len(rows), BATCH_SIZE):
        await connection.execute(statement, rows[start : start + BATCH_SIZE])


def _hash_passwords(users: list[dict[str, Any]], usernames: list[str]) -> None:
    password = os.environ.get(PASSWORD_VARIABLE)
    if not password:
        return
    from argon2 import PasswordHasher

    hasher = PasswordHasher()
    emails = {f"{name}@example.edu" for name in usernames}
    for user in users:
        if user["email"] in emails:
            user["password_hash"] = hasher.hash(password)


async def seed_synthetic(connection: AsyncConnection, *, seed: int | None = None) -> bool:
    """Load the synthetic university. Returns False when it was already loaded."""
    load_all_models()
    exists = await connection.scalar(
        text("SELECT EXISTS (SELECT 1 FROM users WHERE email = :email)"), {"email": MARKER_EMAIL}
    )
    if exists:
        return False
    generator = load_generator()
    dataset = generator.generate(seed if seed is not None else generator.DEFAULT_SEED)
    _hash_passwords(dataset["users"], list(generator.FIXTURE_USERS))

    role_ids = dict((await connection.execute(text("SELECT code, id FROM roles"))).tuples().all())
    if not role_ids:
        raise RuntimeError("load the reference seed first: no roles exist")
    for grant in dataset["user_roles"]:
        grant["role_id"] = role_ids[grant.pop("role_code")]

    # final_grades and grade_change_requests reference each other: amended versions (with an
    # amendment_id) are inserted after the change requests they point to.
    amended = [row for row in dataset["final_grades"] if row["amendment_id"] is not None]
    for table, rows in dataset.items():
        if table == "final_grades":
            rows = [row for row in rows if row["amendment_id"] is None]
        await _insert(connection, table, rows)
        if table == "grade_change_requests":
            await _insert(connection, "final_grades", amended)
    return True
