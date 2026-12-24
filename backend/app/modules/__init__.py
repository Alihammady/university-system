"""Domain modules (docs/module-interfaces.md). Each module owns its tables in ``models.py``."""

from __future__ import annotations

import importlib

# Modules with tables, in dependency order. Alembic and the tests import every model through
# load_all_models() so autogenerate and `alembic check` see the full schema.
MODEL_MODULES: tuple[str, ...] = (
    "identity",
    "academics",
    "scheduling",
    "registration",
    "teaching",
    "grading",
    "requests",
    "approvals",
    "audit",
    "notifications",
    "ai_platform",
    "ml_results",
    "learning",
    "community",
)


def load_all_models() -> None:
    for name in MODEL_MODULES:
        importlib.import_module(f"app.modules.{name}.models")
