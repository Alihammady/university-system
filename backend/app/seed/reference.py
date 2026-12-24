"""Reference data required in every environment (docs/tasks/phase-3-database-codex.md §8.2).

Idempotent: re-running inserts only what is missing and never deletes rows, so role
permissions an administrator adds later (roles are data, docs/database.md §3.1) are kept.
Later Phase 3 PRs extend :func:`seed_reference` with their own reference tables.
"""

from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db.base import uuid7
from app.core.permissions import PERMISSIONS, ROLE_PERMISSIONS, SYSTEM_ROLES
from app.modules.academics.defaults import (
    ACADEMIC_SETTINGS,
    DEFAULT_GRADE_SCALE,
    DEFAULT_GRADE_SCALE_ENTRIES,
)
from app.modules.academics.policies import SAMPLE_POLICIES
from app.modules.ai_platform.defaults import AI_SETTINGS
from app.modules.approvals.defaults import APPROVAL_POLICIES
from app.modules.requests.defaults import REQUEST_ROUTES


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


async def seed_academic_settings(connection: AsyncConnection) -> None:
    """Q-01, Q-04 and Q-09 defaults. Existing keys keep the university's values."""
    for setting in ACADEMIC_SETTINGS:
        await connection.execute(
            text(
                """
                INSERT INTO academic_settings (key, value, description)
                VALUES (:key, CAST(:value AS jsonb), :description)
                ON CONFLICT (key) DO NOTHING
                """
            ),
            {
                "key": setting.key,
                "value": json.dumps(setting.value),
                "description": setting.description,
            },
        )


async def seed_default_grade_scale(connection: AsyncConnection) -> None:
    """The placeholder ``default_4_0`` scale (task §8.3). Edited entries are kept."""
    await connection.execute(
        text(
            """
            INSERT INTO grade_scales (id, name, description_en)
            VALUES (:id, :name, :description)
            ON CONFLICT (name) DO NOTHING
            """
        ),
        {
            "id": uuid7(),
            "name": DEFAULT_GRADE_SCALE,
            "description": "4.0 scale with a placeholder letter mapping the university can edit "
            "(Q-01).",
        },
    )
    for entry in DEFAULT_GRADE_SCALE_ENTRIES:
        await connection.execute(
            text(
                """
                INSERT INTO grade_scale_entries
                    (id, grade_scale_id, letter, min_score, grade_points, counts_in_gpa)
                SELECT :id, gs.id, :letter, :min_score, :grade_points, :counts_in_gpa
                FROM grade_scales gs
                WHERE gs.name = :scale
                ON CONFLICT (grade_scale_id, letter) DO NOTHING
                """
            ),
            {
                "id": uuid7(),
                "scale": DEFAULT_GRADE_SCALE,
                "letter": entry.letter,
                "min_score": entry.min_score,
                "grade_points": entry.grade_points,
                "counts_in_gpa": entry.counts_in_gpa,
            },
        )


async def seed_approval_policies(connection: AsyncConnection) -> None:
    """Q-02 approval policies (task §8.2). Existing operations keep the university's values."""
    for policy in APPROVAL_POLICIES:
        await connection.execute(
            text(
                """
                INSERT INTO approval_policies
                    (id, operation, mode, approver_permission, min_approvers, notify_roles,
                     description)
                VALUES (:id, :operation, :mode, :permission, :min_approvers, :notify_roles,
                        :description)
                ON CONFLICT (operation) DO NOTHING
                """
            ),
            {
                "id": uuid7(),
                "operation": policy.operation,
                "mode": policy.mode,
                "permission": policy.approver_permission,
                "min_approvers": policy.min_approvers,
                "notify_roles": list(policy.notify_roles),
                "description": policy.description,
            },
        )


async def seed_request_routes(connection: AsyncConnection) -> None:
    """Default route per request type (task §5.8). Existing steps are kept."""
    for request_type, step_no, role in REQUEST_ROUTES:
        await connection.execute(
            text(
                """
                INSERT INTO request_routes (id, request_type, step_no, assignee_role)
                VALUES (:id, :request_type, :step_no, :role)
                ON CONFLICT (request_type, step_no) DO NOTHING
                """
            ),
            {"id": uuid7(), "request_type": request_type, "step_no": step_no, "role": role},
        )


async def seed_ai_settings(connection: AsyncConnection) -> None:
    """AI off, limits 0, provider mock (task §8.2). Existing keys keep their values."""
    for key, value, description in AI_SETTINGS:
        await connection.execute(
            text(
                """
                INSERT INTO ai_settings (key, value, description)
                VALUES (:key, CAST(:value AS jsonb), :description)
                ON CONFLICT (key) DO NOTHING
                """
            ),
            {"key": key, "value": json.dumps(value), "description": description},
        )


async def seed_sample_policies(connection: AsyncConnection) -> None:
    """Synthetic policies with one English and one Arabic chunk each (task §8.4)."""
    for policy in SAMPLE_POLICIES:
        await connection.execute(
            text(
                """
                INSERT INTO policy_documents (id, title_en, title_ar, version, status)
                VALUES (:id, :title_en, :title_ar, 'synthetic-1', 'published')
                ON CONFLICT (title_en, version) DO NOTHING
                """
            ),
            {"id": uuid7(), "title_en": policy.title_en, "title_ar": policy.title_ar},
        )
        for index, (language, content) in enumerate(
            (("en", policy.content_en), ("ar", policy.content_ar))
        ):
            await connection.execute(
                text(
                    """
                    INSERT INTO policy_chunks (id, document_id, chunk_index, language, content)
                    SELECT :id, d.id, :index, :language, :content
                    FROM policy_documents d
                    WHERE d.title_en = :title_en AND d.version = 'synthetic-1'
                    ON CONFLICT (document_id, chunk_index) DO NOTHING
                    """
                ),
                {
                    "id": uuid7(),
                    "index": index,
                    "language": language,
                    "content": content,
                    "title_en": policy.title_en,
                },
            )


async def seed_reference(connection: AsyncConnection) -> None:
    """Load every reference table. Runs inside the caller's transaction."""
    await seed_roles_and_permissions(connection)
    await seed_academic_settings(connection)
    await seed_default_grade_scale(connection)
    await seed_approval_policies(connection)
    await seed_request_routes(connection)
    await seed_ai_settings(connection)
    await seed_sample_policies(connection)
