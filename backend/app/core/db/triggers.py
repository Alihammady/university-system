"""SQL for attaching the shared updated_at trigger in table migrations."""

from __future__ import annotations

import re

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")


def _quote_qualified(name: str) -> str:
    parts = name.split(".")
    if not 1 <= len(parts) <= 2 or not all(_IDENTIFIER.match(part) for part in parts):
        raise ValueError(f"invalid table name: {name!r}")
    return ".".join(f'"{part}"' for part in parts)


def create_updated_at_trigger(table: str) -> str:
    """Return SQL that keeps ``updated_at`` current on ``table`` (``name`` or ``schema.name``).

    Use in every migration that creates a table with the standard columns:
    ``op.execute(create_updated_at_trigger("users"))``.
    """
    table_name = table.split(".")[-1]
    return (
        f'CREATE TRIGGER "trg_{table_name}_set_updated_at" '
        f"BEFORE UPDATE ON {_quote_qualified(table)} "
        "FOR EACH ROW EXECUTE FUNCTION app.set_updated_at()"
    )


def drop_updated_at_trigger(table: str) -> str:
    """Return SQL that removes the trigger created by :func:`create_updated_at_trigger`."""
    table_name = table.split(".")[-1]
    return f'DROP TRIGGER IF EXISTS "trg_{table_name}_set_updated_at" ON {_quote_qualified(table)}'
