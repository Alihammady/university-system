"""Loading the synthetic university (task §8.1, §10 item 14) into a migrated database.

The load runs in a transaction that is rolled back, so the generated catalog never collides with
the rows other tests create.
"""

from __future__ import annotations

import time

import pytest
from argon2 import PasswordHasher
from sqlalchemy import text

from app.seed.synthetic import load_generator, seed_synthetic

pytestmark = pytest.mark.usefixtures("reference_data")


async def count(connection, table: str) -> int:
    return await connection.scalar(text(f"SELECT count(*) FROM {table}"))


async def test_full_load_is_complete_fast_and_idempotent(migrator_tx, monkeypatch) -> None:
    monkeypatch.setenv("SEED_USER_PASSWORD", "test-only-password")
    dataset = load_generator().generate()
    before = {table: await count(migrator_tx, table) for table in dataset}

    started = time.monotonic()
    assert await seed_synthetic(migrator_tx) is True
    assert time.monotonic() - started < 300  # task §10 item 14: under five minutes

    for table, rows in dataset.items():
        assert await count(migrator_tx, table) - before[table] == len(rows), table
    assert await seed_synthetic(migrator_tx) is False
    assert await count(migrator_tx, "users") - before["users"] == len(dataset["users"])

    result = await migrator_tx.execute(
        text("SELECT email, password_hash FROM users WHERE email LIKE '%@example.edu'")
    )
    hashes = dict(result.tuples().all())
    with_password = {email for email, value in hashes.items() if value}
    assert with_password == {f"{name}@example.edu" for name in load_generator().FIXTURE_USERS}
    assert PasswordHasher().verify(hashes["reg_main@example.edu"], "test-only-password")

    # Section seat counts agree with the enrollments the triggers and RLS will see.
    mismatched = await migrator_tx.scalar(
        text(
            "SELECT count(*) FROM sections s JOIN semesters t ON t.id = s.semester_id"
            " WHERE t.id = ANY(:semesters) AND s.enrolled_count <> ("
            " SELECT count(*) FROM enrollments e WHERE e.section_id = s.id"
            " AND e.status IN ('enrolled', 'completed'))"
        ),
        {"semesters": [row["id"] for row in dataset["semesters"]]},
    )
    assert mismatched == 0

    amended = (
        await migrator_tx.execute(
            text(
                "SELECT v2.status, v1.status, r.status FROM final_grades v2"
                " JOIN grade_change_requests r ON r.id = v2.amendment_id"
                " JOIN final_grades v1 ON v1.id = r.final_grade_id"
            )
        )
    ).one()
    assert tuple(amended) == ("published", "superseded", "applied")
