"""SQLAlchemy metadata conventions and common row columns."""

from __future__ import annotations

import secrets
import time
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import DateTime, FetchedValue, ForeignKey, MetaData, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Index and unique names include every column (column_0_N_name), so two composite constraints that
# share a first column (e.g. waitlist_entries (section_id, student_user_id) and
# (section_id, position)) get distinct names. SQLAlchemy truncates names over PostgreSQL's
# 63-character limit with a stable hash suffix.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def uuid7() -> UUID:
    """Return a UUIDv7 using the 48-bit Unix millisecond timestamp and 74 random bits.

    Python's built-in UUIDv7 API is not available on the minimum supported Python version, so
    generate the RFC 9562 layout directly. This is application-side generation; PostgreSQL 16
    does not provide a native UUIDv7 generator.
    """
    timestamp_ms = time.time_ns() // 1_000_000
    random_a = secrets.randbits(12)
    random_b = secrets.randbits(62)
    value = (timestamp_ms & 0xFFFFFFFFFFFF) << 80
    value |= 0x7 << 76
    value |= random_a << 64
    value |= 0b10 << 62
    value |= random_b
    return UUID(int=value)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class AuditColumns(Base):
    """Standard columns on every table (docs/database.md §1), without the primary key.

    Use directly for tables keyed by another column (e.g. profiles keyed by ``user_id``);
    otherwise use :class:`BaseModel`. ``created_by``/``updated_by`` are exempt from the
    "index every foreign key" rule: users are never hard-deleted, so no FK check scans them.
    """

    __abstract__ = True

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), sort_order=100
    )
    # Maintained by the app.set_updated_at() trigger, not by the ORM: the ORM never writes this
    # column on UPDATE, so roles with column-limited UPDATE grants (app_worker) are not blocked.
    # Every table migration must attach the trigger (app.core.db.triggers).
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        server_onupdate=FetchedValue(),
        sort_order=101,
    )
    created_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, sort_order=102
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, sort_order=103
    )


class BaseModel(AuditColumns):
    """Standard columns plus a UUIDv7 primary key; subclasses supply ``__tablename__``."""

    __abstract__ = True

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid7, sort_order=-100
    )


def utc_now() -> datetime:
    """Return an aware UTC timestamp for application-side defaults."""
    return datetime.now(UTC)
