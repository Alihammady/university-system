"""Helpers for CHECK constraint expressions shared by the module models."""

from __future__ import annotations


def sql_in(column: str, values: tuple[str, ...]) -> str:
    """Return ``column IN ('a', 'b')`` for a status-style CHECK (statuses are text, not enums)."""
    if any("'" in value for value in values):
        raise ValueError("CHECK values must not contain quotes")
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"
