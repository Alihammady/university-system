"""Time handling (task §10 item 13): instants are timestamptz and survive Beirut DST changes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import text

from app.core.db.base import uuid7
from tests.db.test_academics_scheduling import insert_catalog


async def test_no_timestamp_without_time_zone(migrator_tx) -> None:
    columns = (
        await migrator_tx.execute(
            text(
                "SELECT c.table_name || '.' || c.column_name FROM information_schema.columns c "
                "JOIN pg_class t ON t.relname = c.table_name "
                "JOIN pg_namespace n ON n.oid = t.relnamespace AND n.nspname = c.table_schema "
                "WHERE c.table_schema = 'public' AND c.data_type = 'timestamp without time zone' "
                "AND NOT t.relispartition"
            )
        )
    ).scalars()
    assert list(columns) == []


async def test_beirut_deadline_round_trips_on_dst_change_days(migrator_tx) -> None:
    """23:59 local on the days Lebanon enters (UTC+3) and leaves (UTC+2) daylight saving time."""
    catalog = await insert_catalog(migrator_tx, suffix="T")
    await migrator_tx.execute(text("SET LOCAL TIME ZONE 'Asia/Beirut'"))
    for day, offset in (("2027-03-28", 3), ("2027-10-31", 2)):
        deadline = datetime.fromisoformat(f"{day}T23:59:00").replace(
            tzinfo=timezone(timedelta(hours=offset))
        )
        window_id = uuid7()
        await migrator_tx.execute(
            text(
                "INSERT INTO registration_windows (id, semester_id, opens_at, closes_at, audience) "
                "VALUES (:id, :semester, :opens, :closes, '{}'::jsonb)"
            ),
            {
                "id": window_id,
                "semester": catalog.semester_id,
                "opens": deadline - timedelta(days=5),
                "closes": deadline,
            },
        )
        stored, local = (
            await migrator_tx.execute(
                text(
                    "SELECT closes_at, to_char(closes_at, 'YYYY-MM-DD HH24:MI OF') "
                    "FROM registration_windows WHERE id = :id"
                ),
                {"id": window_id},
            )
        ).one()
        assert stored == deadline
        assert stored.astimezone(UTC) == deadline.astimezone(UTC)
        assert local == f"{day} 23:59 +0{offset}"
