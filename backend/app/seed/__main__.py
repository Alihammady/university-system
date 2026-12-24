"""Command line: ``python -m app.seed [reference|synthetic|lms|all]`` (``make seed`` runs
``all``).

Runs as ``app_migrator`` (``MIGRATOR_DATABASE_URL``), the role that owns the tables, because
seeding is a deployment step like a migration. ``reference`` is required in every environment;
``synthetic`` loads the generated university (ml/data/synthetic) for development and demos, and
``lms`` adds demo course content, banks, forums and messages for it. All are idempotent.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv

from app.core.db.engine import create_database_engine
from app.seed.lms import seed_lms
from app.seed.reference import seed_reference
from app.seed.synthetic import seed_synthetic

TARGETS = ("reference", "synthetic", "lms", "all")


async def run(target: str) -> None:
    engine = create_database_engine(role="migrator")
    try:
        async with engine.begin() as connection:
            if target in ("reference", "all"):
                await seed_reference(connection)
            if target in ("synthetic", "all"):
                loaded = await seed_synthetic(connection)
                if not loaded:
                    print("Synthetic data already present; nothing added.")
            if target in ("lms", "all"):
                if not await seed_lms(connection):
                    print("LMS demo content already present; nothing added.")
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
