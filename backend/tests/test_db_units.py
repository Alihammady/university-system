"""Unit tests for the database foundation that need no running PostgreSQL."""

from __future__ import annotations

from uuid import RFC_4122

import pytest
from sqlalchemy import Column, FetchedValue, Index, Integer, MetaData, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.core.db.base import NAMING_CONVENTION, AuditColumns, uuid7
from app.core.db.triggers import create_updated_at_trigger, drop_updated_at_trigger


def test_uuid7_uses_rfc_version_and_variant_bits() -> None:
    value = uuid7()
    assert value.version == 7
    assert value.variant == RFC_4122
    timestamp_ms = value.int >> 80
    assert timestamp_ms > 1_700_000_000_000


def test_uuid7_values_are_unique() -> None:
    assert len({uuid7() for _ in range(10_000)}) == 10_000


def test_naming_convention_distinguishes_composites_with_the_same_first_column() -> None:
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    table = Table(
        "waitlist_entries",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("section_id", Integer),
        Column("student_user_id", Integer),
        Column("position", Integer),
        UniqueConstraint("section_id", "student_user_id"),
        UniqueConstraint("section_id", "position"),
    )
    first = Index(None, table.c.section_id, table.c.student_user_id)
    second = Index(None, table.c.section_id, table.c.position)
    dialect = postgresql.dialect()
    ddl = str(CreateTable(table).compile(dialect=dialect))

    assert "uq_waitlist_entries_section_id_student_user_id" in ddl
    assert "uq_waitlist_entries_section_id_position" in ddl
    assert "ix_waitlist_entries_section_id_student_user_id" in str(
        CreateIndex(first).compile(dialect=dialect)
    )
    assert "ix_waitlist_entries_section_id_position" in str(
        CreateIndex(second).compile(dialect=dialect)
    )


def test_updated_at_is_server_maintained_not_written_by_the_orm() -> None:
    column = AuditColumns.__dict__["updated_at"].column
    assert column.onupdate is None
    assert isinstance(column.server_onupdate, FetchedValue)
    assert column.server_default is not None


def test_updated_at_trigger_sql() -> None:
    assert create_updated_at_trigger("app.probe") == (
        'CREATE TRIGGER "trg_probe_set_updated_at" BEFORE UPDATE ON "app"."probe" '
        "FOR EACH ROW EXECUTE FUNCTION app.set_updated_at()"
    )
    assert drop_updated_at_trigger("users") == (
        'DROP TRIGGER IF EXISTS "trg_users_set_updated_at" ON "users"'
    )


@pytest.mark.parametrize("name", ["", "Users", "a.b.c", 'users"; DROP TABLE x; --', "1users"])
def test_updated_at_trigger_rejects_unsafe_table_names(name: str) -> None:
    with pytest.raises(ValueError, match="invalid table name"):
        create_updated_at_trigger(name)
