"""Schema-wide rules that every Phase 3 table must follow (task §4.2, §4.4, §10 item 2).

These tests read the catalogue, so each later PR is checked automatically: a new table without
standard columns, an ``updated_at`` trigger, indexed foreign keys or the exact worker grants
fails here.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.db.expected_grants import WORKER_COLUMN_GRANTS, WORKER_TABLE_GRANTS

STANDARD_COLUMNS = {"created_at", "updated_at", "created_by", "updated_by"}
# created_by/updated_by reference users, which are never hard-deleted (AuditColumns docstring).
FK_INDEX_EXEMPT_COLUMNS = {"created_by", "updated_by"}
SYSTEM_TABLES = {"alembic_version"}


async def application_tables(connection) -> list[str]:
    # Ordinary and partitioned tables; partitions (audit_log_YYYY_MM) inherit from their parent.
    rows = await connection.execute(
        text(
            "SELECT c.relname AS table_name FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition "
            "ORDER BY 1"
        )
    )
    return [row.table_name for row in rows if row.table_name not in SYSTEM_TABLES]


@pytest.mark.asyncio
async def test_every_table_has_the_standard_columns(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        tables = await application_tables(connection)
        assert tables, "no application tables found"
        for table in tables:
            columns = set(
                await connection.scalars(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name = :t"
                    ),
                    {"t": table},
                )
            )
            assert STANDARD_COLUMNS <= columns, f"{table} lacks {STANDARD_COLUMNS - columns}"


@pytest.mark.asyncio
async def test_every_table_has_the_updated_at_trigger(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        missing = (
            await connection.scalars(
                text(
                    """
                    SELECT c.relname FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
                      AND c.relname <> 'alembic_version'
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_trigger t
                          WHERE t.tgrelid = c.oid AND NOT t.tgisinternal
                            AND t.tgfoid = 'app.set_updated_at()'::regprocedure
                      )
                    """
                )
            )
        ).all()
    assert missing == []


@pytest.mark.asyncio
async def test_every_foreign_key_is_indexed(role_engines) -> None:
    """Task §4.4: an index whose leading columns are the FK columns must exist."""
    async with role_engines["app_migrator"].connect() as connection:
        rows = (
            await connection.execute(
                text(
                    """
                    SELECT con.conrelid::regclass::text AS table_name, con.conname,
                           array_agg(att.attname ORDER BY k.ord) AS columns,
                           con.conkey
                    FROM pg_constraint con
                    JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord) ON true
                    JOIN pg_attribute att
                      ON att.attrelid = con.conrelid AND att.attnum = k.attnum
                    JOIN pg_namespace n ON n.oid = con.connamespace
                    WHERE con.contype = 'f' AND n.nspname = 'public'
                      AND NOT EXISTS (
                          SELECT 1 FROM pg_index i
                          WHERE i.indrelid = con.conrelid
                            AND (i.indkey::int2[])[0:array_length(con.conkey, 1) - 1]
                                = con.conkey
                      )
                    GROUP BY con.conrelid, con.conname, con.conkey
                    """
                )
            )
        ).all()
    unindexed = [
        f"{row.table_name}.{','.join(row.columns)}"
        for row in rows
        if not set(row.columns) <= FK_INDEX_EXEMPT_COLUMNS
    ]
    assert unindexed == []


@pytest.mark.asyncio
async def test_worker_grants_match_the_matrix_exactly(role_engines) -> None:
    """Task §10 item 2: compare app_worker's catalogue grants with the §4.2 matrix."""
    async with role_engines["app_migrator"].connect() as connection:
        table_rows = (
            await connection.execute(
                text(
                    "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                    "WHERE grantee = 'app_worker' AND table_schema = 'public'"
                )
            )
        ).all()
        column_rows = (
            await connection.execute(
                text(
                    """
                    SELECT c.relname AS table_name, a.attname AS column_name,
                           acl.privilege_type
                    FROM pg_attribute a
                    JOIN pg_class c ON c.oid = a.attrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    CROSS JOIN LATERAL aclexplode(a.attacl) acl
                    WHERE n.nspname = 'public' AND a.attacl IS NOT NULL
                      AND acl.grantee = 'app_worker'::regrole
                    """
                )
            )
        ).all()
    actual_tables: dict[str, set[str]] = {}
    for row in table_rows:
        actual_tables.setdefault(row.table_name, set()).add(row.privilege_type)
    actual_columns: dict[tuple[str, str], set[str]] = {}
    for row in column_rows:
        actual_columns.setdefault((row.table_name, row.privilege_type), set()).add(row.column_name)
    assert actual_tables == WORKER_TABLE_GRANTS
    assert actual_columns == WORKER_COLUMN_GRANTS


@pytest.mark.asyncio
async def test_api_can_read_every_module_table(role_engines) -> None:
    async with role_engines["app_migrator"].connect() as connection:
        tables = await application_tables(connection)
        unreadable = [
            table
            for table in tables
            if not await connection.scalar(
                text("SELECT has_table_privilege('app_api', :t, 'SELECT')"),
                {"t": f"public.{table}"},
            )
        ]
    # Every table is readable by the API except the outbox, where it may only INSERT, and the
    # worker-only outbox receipts (task §4.2, §6).
    assert set(unreadable) == {"outbox", "outbox_receipts"}
