"""Command line: ``python -m app.seed [reference]`` (used by ``make seed``).

Runs as ``app_migrator`` (``MIGRATOR_DATABASE_URL``), the role that owns the tables, because
seeding is a deployment step like a migration. The synthetic university (PR 10) is added here
as a second target.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv

from app.core.db.engine import create_database_engine
from app.seed.reference import seed_reference

TARGETS = ("reference",)


async def run(target: str) -> None:
    engine = create_database_engine(role="migrator")
    try:
        async with engine.begin() as connection:
            if target == "reference":
                await seed_reference(connection)
    finally:
        await engine.dispose()


def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
    parser = argparse.ArgumentParser(description="Load seed data into the database.")
    parser.add_argument("target", nargs="?", default="reference", choices=TARGETS)
    arguments = parser.parse_args()
    asyncio.run(run(arguments.target))
    print(f"Seeded: {arguments.target}")


if __name__ == "__main__":
    main()
