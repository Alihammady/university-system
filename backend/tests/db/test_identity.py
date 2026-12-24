"""Identity and people tables (Phase 3 PR 2): constraints, reference seed and role access."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.db.base import uuid7
from app.core.permissions import (
    HUMAN_ONLY_PERMISSIONS,
    PERMISSION_CODES,
    ROLE_PERMISSIONS,
    SERVICE_PERMISSION_CODES,
    SYSTEM_ROLES,
)
from tests.conftest import assert_violates

PERMISSION_DENIED = "permission denied"
CHECK = "violates check constraint"
UNIQUE = "duplicate key value violates unique constraint"

# Task §5.1: every permission the catalogue must contain.
REQUIRED_PERMISSIONS = {
    "self:read", "enrollment:read_own", "grade:read_own", "attendance:read_own",
    "schedule:read_own", "assessment:read_own", "material:read_enrolled", "policy:read",
    "recommendation:read_own", "enrollment:propose_own", "request:propose_own",
    "section:read_assigned", "roster:read_assigned", "grade:read_assigned",
    "attendance:read_assigned", "submission:read_assigned", "risk:read_assigned",
    "grade:propose_draft", "assessment:propose", "announcement:propose", "risk_alert:read",
    "student_record:read", "request:read_assigned", "request:propose_decision",
    "risk_alert:propose_update", "user:read", "section:read", "registration:read", "report:run",
    "section:propose", "user:propose", "bulk:propose", "risk:read", "recommendation:read",
    "analytics:read", "grade:write_draft", "grade:approve_amendment", "ml_results:write",
    "ml_snapshots:read", "waitlist:promote",
}  # fmt: skip

# Added in Phase 3 PR 5 for the approval_policies seed (task §5.1 allows additions for review).
APPROVAL_PERMISSIONS = {
    "registration:approve_override", "record:approve_correction", "role:approve_grant",
    "bulk:approve", "ai_settings:approve_limits",
}  # fmt: skip

# Direct portal actions added for the integrated MVP (human-only; agents only propose).
PORTAL_PERMISSIONS = {
    "notification:read_own", "enrollment:write_own", "submission:write_own", "request:create_own",
    "attendance:write_assigned", "assessment:write_assigned", "announcement:write_assigned",
    "grade:submit_final", "grade:publish", "request:decide", "risk_alert:update", "user:write",
    "catalog:write", "audit:read",
    # University-managed accounts (owner request 2026-12-18).
    "account:manage_academic", "self:change_password",
    # LMS conversion (ADR-025).
    "content:write_assigned", "progress:write_own", "question_bank:write",
    "submission:grade_assigned", "forum:participate", "forum:moderate_assigned", "message:send",
}  # fmt: skip

# Permissions declared by the agent tools (agents/policies/tool-schemas.yaml).
_TOOL_SCHEMAS = Path(__file__).resolve().parents[3] / "agents" / "policies" / "tool-schemas.yaml"
AGENT_TOOL_PERMISSIONS = (
    set(
        re.findall(
            r"^\s*permission:\s*([a-z_]+:[a-z_]+(?::[a-z_]+)?)",
            _TOOL_SCHEMAS.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        )
    )
    if _TOOL_SCHEMAS.exists()
    else set()
)


async def insert_user(connection, email: str = "user@example.edu") -> UUID:
    user_id = uuid7()
    await connection.execute(
        text("INSERT INTO users (id, email, full_name_en) VALUES (:id, :email, 'Test User')"),
        {"id": user_id, "email": email},
    )
    return user_id


async def role_id(connection, code: str) -> UUID:
    return await connection.scalar(text("SELECT id FROM roles WHERE code = :c"), {"c": code})


# --- users and identities ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_user_email_is_case_insensitively_unique(migrator_tx) -> None:
    await insert_user(migrator_tx, "Sara.Khalil@example.edu")
    await assert_violates(
        migrator_tx,
        "INSERT INTO users (id, email, full_name_en) VALUES (:id, 'sara.khalil@EXAMPLE.edu', 'X')",
        {"id": uuid7()},
        match=UNIQUE,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("column", "value"),
    [("status", "suspended"), ("preferred_locale", "fr"), ("full_name_en", "")],
)
async def test_user_checks(migrator_tx, column: str, value: str) -> None:
    user_id = await insert_user(migrator_tx)
    await assert_violates(
        migrator_tx,
        f"UPDATE users SET {column} = :value WHERE id = :id",
        {"value": value, "id": user_id},
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_user_defaults_and_sso_only_account(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    row = (
        await migrator_tx.execute(
            text("SELECT password_hash, preferred_locale, status FROM users WHERE id = :id"),
            {"id": user_id},
        )
    ).one()
    assert row.password_hash is None  # SSO-only accounts have no password (ADR-003)
    assert (row.preferred_locale, row.status) == ("en", "active")


@pytest.mark.asyncio
async def test_user_identity_provider_subject_is_unique(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    statement = (
        "INSERT INTO user_identities (id, user_id, provider, subject) "
        "VALUES (:id, :user_id, 'microsoft', 'oid-1')"
    )
    await migrator_tx.execute(text(statement), {"id": uuid7(), "user_id": user_id})
    await assert_violates(migrator_tx, statement, {"id": uuid7(), "user_id": user_id}, match=UNIQUE)


# --- roles and grants ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_advisor_role_cannot_be_created(migrator_tx) -> None:
    await assert_violates(
        migrator_tx,
        "INSERT INTO roles (id, code, name_en) VALUES (:id, 'advisor', 'Advisor')",
        {"id": uuid7()},
        match=CHECK,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["grade", "Grade:read", "grade:read:own:extra", "grade read"])
async def test_permission_code_format(migrator_tx, code: str) -> None:
    await assert_violates(
        migrator_tx,
        "INSERT INTO permissions (id, code) VALUES (:id, :code)",
        {"id": uuid7(), "code": code},
        match=CHECK,
    )


@pytest.mark.asyncio
async def test_user_role_scope_rules(migrator_tx, reference_data) -> None:
    user_id = await insert_user(migrator_tx)
    dept_head = await role_id(migrator_tx, "dept_head")
    insert = (
        "INSERT INTO user_roles (id, user_id, role_id, scope_type, scope_id) "
        "VALUES (:id, :user_id, :role_id, :scope_type, :scope_id)"
    )
    base = {"user_id": user_id, "role_id": dept_head}
    # A department scope needs a scope_id; a global grant must not have one.
    await assert_violates(
        migrator_tx,
        insert,
        {**base, "id": uuid7(), "scope_type": "department", "scope_id": None},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        insert,
        {**base, "id": uuid7(), "scope_type": "global", "scope_id": uuid7()},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        insert,
        {**base, "id": uuid7(), "scope_type": "faculty", "scope_id": uuid7()},
        match=CHECK,
    )
    # The same global grant twice is a duplicate even though scope_id is NULL.
    await migrator_tx.execute(
        text(insert), {**base, "id": uuid7(), "scope_type": "global", "scope_id": None}
    )
    await assert_violates(
        migrator_tx,
        insert,
        {**base, "id": uuid7(), "scope_type": "global", "scope_id": None},
        match=UNIQUE,
    )
    # Department Head of two different departments is allowed.
    department = uuid7()
    for scope_id in (department, uuid7()):
        await migrator_tx.execute(
            text(insert),
            {**base, "id": uuid7(), "scope_type": "department", "scope_id": scope_id},
        )
    await assert_violates(
        migrator_tx,
        insert,
        {**base, "id": uuid7(), "scope_type": "department", "scope_id": department},
        match=UNIQUE,
    )


# --- credentials and delegations -----------------------------------------------------------


@pytest.mark.asyncio
async def test_refresh_token_rules(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    insert = (
        "INSERT INTO refresh_tokens (id, user_id, token_hash, family_id, expires_at) "
        "VALUES (:id, :user_id, :hash, :family, now() + :ttl * interval '1 day')"
    )
    params = {"user_id": user_id, "hash": "h1", "family": uuid7(), "ttl": 30}
    await migrator_tx.execute(text(insert), {**params, "id": uuid7()})
    await assert_violates(migrator_tx, insert, {**params, "id": uuid7()}, match=UNIQUE)
    await assert_violates(
        migrator_tx, insert, {**params, "id": uuid7(), "hash": "h2", "ttl": -1}, match=CHECK
    )


@pytest.mark.asyncio
async def test_mfa_factor_type_and_encrypted_secret(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    insert = (
        "INSERT INTO mfa_factors (id, user_id, type, secret_encrypted) "
        "VALUES (:id, :user_id, :type, :secret)"
    )
    await assert_violates(
        migrator_tx,
        insert,
        {"id": uuid7(), "user_id": user_id, "type": "sms", "secret": b"x"},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        insert,
        {"id": uuid7(), "user_id": user_id, "type": "totp", "secret": None},
        match="null value",
    )


@pytest.mark.asyncio
async def test_agent_delegation_rules(migrator_tx) -> None:
    user_id = await insert_user(migrator_tx)
    insert = (
        "INSERT INTO agent_delegations (id, task_id, user_id, agent, active_role, scopes, "
        "issued_at, expires_at) VALUES (:id, :task, :user_id, :agent, 'student', "
        "ARRAY['grade:read_own'], now(), now() + :minutes * interval '1 minute')"
    )
    params = {"user_id": user_id, "agent": "student_agent", "minutes": 10}
    task = uuid7()
    await migrator_tx.execute(text(insert), {**params, "id": uuid7(), "task": task})
    await assert_violates(
        migrator_tx, insert, {**params, "id": uuid7(), "task": task}, match=UNIQUE
    )
    await assert_violates(
        migrator_tx,
        insert,
        {**params, "id": uuid7(), "task": uuid7(), "agent": "advisor_agent"},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx,
        insert,
        {**params, "id": uuid7(), "task": uuid7(), "minutes": -5},
        match=CHECK,
    )


# --- people profiles -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_student_profile_rules(migrator_tx) -> None:
    first, second = (
        await insert_user(migrator_tx, "a@example.edu"),
        await insert_user(migrator_tx, "b@example.edu"),
    )
    insert = "INSERT INTO student_profiles (user_id, student_number) VALUES (:user_id, :number)"
    await migrator_tx.execute(text(insert), {"user_id": first, "number": "S2027001"})
    await assert_violates(
        migrator_tx, insert, {"user_id": second, "number": "S2027001"}, match=UNIQUE
    )
    await assert_violates(
        migrator_tx,
        "UPDATE student_profiles SET standing = 'expelled' WHERE user_id = :id",
        {"id": first},
        match=CHECK,
    )
    await assert_violates(
        migrator_tx, insert, {"user_id": uuid7(), "number": "S2027002"}, match="foreign key"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("table", ["instructor_profiles", "staff_profiles"])
async def test_employee_number_is_unique(migrator_tx, table: str) -> None:
    first, second = (
        await insert_user(migrator_tx, "a@example.edu"),
        await insert_user(migrator_tx, "b@example.edu"),
    )
    insert = f"INSERT INTO {table} (user_id, employee_number) VALUES (:user_id, 'E100')"
    await migrator_tx.execute(text(insert), {"user_id": first})
    await assert_violates(migrator_tx, insert, {"user_id": second}, match=UNIQUE)


# --- reference seed --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seeded_roles_are_the_five_system_roles(migrator_tx, reference_data) -> None:
    rows = (await migrator_tx.execute(text("SELECT code, is_system FROM roles"))).all()
    assert {row.code for row in rows} == {role.code for role in SYSTEM_ROLES}
    assert {row.code for row in rows} == {
        "student",
        "instructor",
        "admin",
        "dept_head",
        "registrar",
    }
    assert all(row.is_system for row in rows)


@pytest.mark.asyncio
async def test_permission_catalogue_matches_the_task(migrator_tx, reference_data) -> None:
    # Task §5.1 list, plus the approval permissions added in PR 5 (listed for review).
    assert PERMISSION_CODES == REQUIRED_PERMISSIONS | APPROVAL_PERMISSIONS | PORTAL_PERMISSIONS
    # Portal actions are human-only; reading your own notifications is open to agents too.
    assert PORTAL_PERMISSIONS - {"notification:read_own"} <= HUMAN_ONLY_PERMISSIONS
    assert "notification:read_own" not in HUMAN_ONLY_PERMISSIONS
    rows = (await migrator_tx.execute(text("SELECT code, kind FROM permissions"))).all()
    assert {row.code for row in rows} == PERMISSION_CODES
    assert {row.code for row in rows if row.kind == "service"} == SERVICE_PERMISSION_CODES
    assert SERVICE_PERMISSION_CODES == {"ml_results:write", "ml_snapshots:read", "waitlist:promote"}


@pytest.mark.asyncio
async def test_role_matrix_matches_code_and_has_no_service_scopes(
    migrator_tx, reference_data
) -> None:
    rows = (
        await migrator_tx.execute(
            text(
                "SELECT r.code AS role, p.code AS permission, p.kind FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
            )
        )
    ).all()
    seeded = {(row.role, row.permission) for row in rows}
    expected = {(role, perm) for role, perms in ROLE_PERMISSIONS.items() for perm in perms}
    assert seeded == expected
    assert all(row.kind == "user" for row in rows)


def test_role_matrix_respects_security_matrix() -> None:
    """Spot checks against docs/security.md §3.2 that must never regress."""
    assert "grade:approve_amendment" not in ROLE_PERMISSIONS["instructor"]
    assert "grade:approve_amendment" in ROLE_PERMISSIONS["dept_head"]
    assert "grade:approve_amendment" in ROLE_PERMISSIONS["registrar"]
    # Q-07: students do not see risk scores.
    assert not {p for p in ROLE_PERMISSIONS["student"] if p.startswith("risk")}
    # No admin tool can grant roles, read the audit log or change AI settings (mcp-tools §4.4).
    # No agent tool can grant roles, read the audit log or change AI settings (mcp-tools §4.4),
    # and no tool carries an approval permission (approve/reject are human_only).
    assert not any(
        p.startswith(("role:", "audit:", "ai_settings:")) for p in AGENT_TOOL_PERMISSIONS
    )
    assert not AGENT_TOOL_PERMISSIONS & HUMAN_ONLY_PERMISSIONS
    assert AGENT_TOOL_PERMISSIONS <= PERMISSION_CODES
    for permissions in ROLE_PERMISSIONS.values():
        assert not set(permissions) & SERVICE_PERMISSION_CODES


@pytest.mark.asyncio
async def test_reference_seed_is_idempotent(role_engines, reference_data) -> None:
    from app.seed.reference import seed_reference

    count_sql = text(
        "SELECT (SELECT count(*) FROM roles), (SELECT count(*) FROM permissions), "
        "(SELECT count(*) FROM role_permissions)"
    )
    async with role_engines["app_migrator"].connect() as connection:
        before = (await connection.execute(count_sql)).one()
    async with role_engines["app_migrator"].begin() as connection:
        await seed_reference(connection)
    async with role_engines["app_migrator"].connect() as connection:
        after = (await connection.execute(count_sql)).one()
    assert before == after


@pytest.mark.asyncio
async def test_service_scopes_cannot_be_granted_to_roles(migrator_tx, reference_data) -> None:
    await assert_violates(
        migrator_tx,
        "INSERT INTO role_permissions (id, role_id, permission_id) "
        "SELECT :id, r.id, p.id FROM roles r, permissions p "
        "WHERE r.code = 'admin' AND p.code = 'waitlist:promote'",
        {"id": uuid7()},
        match="cannot be granted to a role",
    )
    # A granted user permission cannot be turned into a service scope afterwards.
    await assert_violates(
        migrator_tx,
        "UPDATE permissions SET kind = 'service' WHERE code = 'grade:read_own'",
        match="cannot become a service scope",
    )


# --- role access (ADR-024, task §4.2) -----------------------------------------------------


@pytest.mark.asyncio
async def test_worker_reads_only_notification_columns_of_users(role_engines) -> None:
    async with role_engines["app_worker"].connect() as connection:
        await connection.execute(text("SELECT id, email, preferred_locale, status FROM users"))
        await connection.execute(text("SELECT user_id, role_id FROM user_roles"))
        await connection.execute(text("SELECT code FROM roles"))
        for statement in (
            "SELECT password_hash FROM users",
            "SELECT full_name_en FROM users",
            "SELECT * FROM users",
            "SELECT * FROM refresh_tokens",
            "SELECT * FROM mfa_factors",
            "SELECT * FROM user_identities",
            "SELECT * FROM login_attempts",
            "SELECT * FROM agent_delegations",
            "SELECT * FROM permissions",
            "SELECT * FROM student_profiles",
            "UPDATE users SET status = 'locked'",
            "INSERT INTO user_roles (id) VALUES (gen_random_uuid())",
            "DELETE FROM user_roles",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()


@pytest.mark.asyncio
async def test_api_cannot_delete_people_or_catalogue_rows(role_engines) -> None:
    async with role_engines["app_api"].connect() as connection:
        for table in ("users", "roles", "permissions", "student_profiles", "agent_delegations"):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(f"DELETE FROM {table}"))
            await connection.rollback()


@pytest.mark.asyncio
async def test_readonly_cannot_read_credentials(engine_for) -> None:
    async with engine_for("app_readonly").connect() as connection:
        await connection.execute(text("SELECT id, email, full_name_en FROM users"))
        for statement in (
            "SELECT password_hash FROM users",
            "SELECT * FROM refresh_tokens",
            "SELECT * FROM mfa_factors",
            "SELECT * FROM user_identities",
            "SELECT * FROM login_attempts",
            "SELECT * FROM agent_delegations",
        ):
            with pytest.raises(DBAPIError, match=PERMISSION_DENIED):
                await connection.execute(text(statement))
            await connection.rollback()
