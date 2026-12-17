"""Reference data required in every environment (docs/tasks/phase-3-database-codex.md §8.2).

Idempotent: re-running inserts only what is missing and never deletes rows, so role
permissions an administrator adds later (roles are data, docs/database.md §3.1) are kept.
Later Phase 3 PRs extend :func:`seed_reference` with their own reference tables.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db.base import uuid7
from app.core.permissions import PERMISSIONS, ROLE_PERMISSIONS, SYSTEM_ROLES


async def seed_roles_and_permissions(connection: AsyncConnection) -> None:
    for role in SYSTEM_ROLES:
        await connection.execute(
            text(
                """
                INSERT INTO roles (id, code, name_en, name_ar, is_system)
                VALUES (:id, :code, :name_en, :name_ar, true)
                ON CONFLICT (code) DO UPDATE
                SET name_en = EXCLUDED.name_en, name_ar = EXCLUDED.name_ar, is_system = true
                """
            ),
            {"id": uuid7(), "code": role.code, "name_en": role.name_en, "name_ar": role.name_ar},
        )
    for permission in PERMISSIONS:
        await connection.execute(
            text(
                """
                INSERT INTO permissions (id, code, kind, description_en)
                VALUES (:id, :code, :kind, :description_en)
                ON CONFLICT (code) DO UPDATE SET description_en = EXCLUDED.description_en
                """
            ),
            {
                "id": uuid7(),
                "code": permission.code,
                "kind": permission.kind,
                "description_en": permission.description_en,
            },
        )
    for role_code, permission_codes in ROLE_PERMISSIONS.items():
        for permission_code in permission_codes:
            await connection.execute(
                text(
                    """
                    INSERT INTO role_permissions (id, role_id, permission_id)
                    SELECT :id, r.id, p.id
                    FROM roles r, permissions p
                    WHERE r.code = :role_code AND p.code = :permission_code
                    ON CONFLICT (role_id, permission_id) DO NOTHING
                    """
                ),
                {"id": uuid7(), "role_code": role_code, "permission_code": permission_code},
            )


async def seed_reference(connection: AsyncConnection) -> None:
    """Load every reference table. Runs inside the caller's transaction."""
    await seed_roles_and_permissions(connection)
