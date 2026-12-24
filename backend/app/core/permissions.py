"""Role and permission catalogue (docs/security.md §3, docs/mcp-tools.md §4, ADR-019, ADR-024).

This module is the code source of truth for the reference seed (``app.seed.reference``). The
role matrix grants nothing beyond docs/security.md §3.2; Phase 6 completes the matrix together
with the authorization test suite. Service scopes are never granted to user roles: the database
rejects that (trigger on ``role_permissions``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PermissionKind = Literal["user", "service"]


@dataclass(frozen=True, slots=True)
class RoleDefinition:
    code: str
    name_en: str
    name_ar: str


@dataclass(frozen=True, slots=True)
class PermissionDefinition:
    code: str
    kind: PermissionKind
    description_en: str


STUDENT = "student"
INSTRUCTOR = "instructor"
ADMIN = "admin"
DEPT_HEAD = "dept_head"
REGISTRAR = "registrar"

# The five system roles. There is no advisor role (ADR-019).
SYSTEM_ROLES: tuple[RoleDefinition, ...] = (
    RoleDefinition(STUDENT, "Student", "طالب"),
    RoleDefinition(INSTRUCTOR, "Instructor", "مدرّس"),
    RoleDefinition(ADMIN, "Administrator", "مسؤول"),
    RoleDefinition(DEPT_HEAD, "Department Head", "رئيس قسم"),
    RoleDefinition(REGISTRAR, "Registrar", "المسجّل"),
)


def _user(code: str, description: str) -> PermissionDefinition:
    return PermissionDefinition(code, "user", description)


def _service(code: str, description: str) -> PermissionDefinition:
    return PermissionDefinition(code, "service", description)


PERMISSIONS: tuple[PermissionDefinition, ...] = (
    # Student agent tools (docs/mcp-tools.md §4.1)
    _user("self:read", "Read own profile"),
    _user("enrollment:read_own", "Read own enrollments and registration eligibility"),
    _user("grade:read_own", "Read own published grades and GPA"),
    _user("attendance:read_own", "Read own attendance"),
    _user("schedule:read_own", "Read own schedule"),
    _user("assessment:read_own", "Read own assessments"),
    _user("material:read_enrolled", "Search materials of enrolled sections"),
    _user("policy:read", "Search university policies"),
    _user("recommendation:read_own", "Read own course recommendations"),
    _user("enrollment:propose_own", "Propose adding or dropping own sections"),
    _user("request:propose_own", "Draft own academic requests"),
    # Instructor agent tools (§4.2)
    _user("section:read_assigned", "Read assigned sections"),
    _user("roster:read_assigned", "Read rosters of assigned sections"),
    _user("grade:read_assigned", "Read gradebooks of assigned sections"),
    _user("attendance:read_assigned", "Read attendance of assigned sections"),
    _user("submission:read_assigned", "Read submissions of assigned sections"),
    _user("risk:read_assigned", "Read risk indicators of assigned sections"),
    _user("grade:propose_draft", "Propose draft scores"),
    _user("assessment:propose", "Propose draft assessments"),
    _user("announcement:propose", "Propose draft announcements"),
    # Registrar tools on the admin server (§4.3, ADR-019)
    _user("risk_alert:read", "Read risk alerts"),
    _user("student_record:read", "Review student performance"),
    _user("request:read_assigned", "Read academic requests routed to the user"),
    _user("request:propose_decision", "Draft decisions on routed academic requests"),
    _user("risk_alert:propose_update", "Draft updates to risk alerts"),
    # General admin tools (§4.4)
    _user("user:read", "Search user accounts"),
    _user("section:read", "Search sections"),
    _user("registration:read", "Read registration status"),
    _user("report:run", "Run reviewed reports"),
    _user("section:propose", "Propose section plans"),
    _user("user:propose", "Propose account changes"),
    _user("bulk:propose", "Propose bulk operations (second-admin approval)"),
    # Data & ML tools (§4.5)
    _user("risk:read", "Read risk scores and explanations (ownership-checked)"),
    _user("recommendation:read", "Read recommendations for a student (ownership-checked)"),
    _user("analytics:read", "Query the reviewed metric catalogue (scope-filtered)"),
    # Core permissions named in docs/security.md
    _user("grade:write_draft", "Write draft grades for own sections"),
    _user("grade:approve_amendment", "Approve amendments to published grades"),
    # Approval permissions for the other approval_policies operations (docs/security.md §5,
    # task §8.2). Approve and reject are human_only endpoints: no agent tool uses these.
    _user("registration:approve_override", "Approve registration overrides"),
    _user("record:approve_correction", "Approve academic record corrections"),
    _user("role:approve_grant", "Approve a privileged role grant (second administrator)"),
    _user("bulk:approve", "Approve a bulk operation (second administrator)"),
    _user(
        "ai_settings:approve_limits",
        "Approve AI spend limit changes (owner or a designated approver; no role by default)",
    ),
    # Direct portal actions by a signed-in person (MVP integration). They are human-only: an
    # agent can only propose (``*:propose*``) and the person confirms in the portal.
    _user("notification:read_own", "Read and dismiss own notifications"),
    _user("enrollment:write_own", "Register for and drop own sections"),
    _user("submission:write_own", "Submit own assignments and quizzes"),
    _user("request:create_own", "Submit own academic requests"),
    _user("attendance:write_assigned", "Record attendance for assigned sections"),
    _user("assessment:write_assigned", "Create and publish assessments in assigned sections"),
    _user("announcement:write_assigned", "Publish announcements in assigned sections"),
    _user("grade:submit_final", "Submit final grades of assigned sections"),
    _user("grade:publish", "Publish submitted final grades"),
    _user("request:decide", "Decide academic request steps routed to the user's role"),
    _user("risk_alert:update", "Acknowledge and close risk alerts"),
    _user("user:write", "Create and deactivate user accounts"),
    _user(
        "account:manage_academic",
        "Create student and instructor accounts, deactivate them and start password resets",
    ),
    _user("self:change_password", "Change own password (current password required)"),
    # LMS (ADR-025). Human-only: agents may only read or propose.
    _user("content:write_assigned", "Build modules and lessons in assigned course offerings"),
    _user("progress:write_own", "Record own progress through course content"),
    _user("question_bank:write", "Manage question banks for courses the user teaches"),
    _user("submission:grade_assigned", "Grade submissions and give feedback in assigned offerings"),
    _user("forum:participate", "Post in the discussion forums of own course offerings"),
    _user("forum:moderate_assigned", "Pin, lock and remove posts in assigned offerings"),
    _user("message:send", "Send private messages to course participants"),
    _user("catalog:write", "Manage courses, semesters and sections"),
    _user("audit:read", "Read the audit log"),
    # Service credential scopes (never granted to user roles)
    _service("ml_results:write", "ML service: write scores and recommendations"),
    _service("ml_snapshots:read", "ML service: read pseudonymized training snapshots"),
    _service("waitlist:promote", "Worker: ask the Core API to promote a waitlisted student"),
)

_COMMON = (
    "self:read",
    "policy:read",
    "notification:read_own",
    "self:change_password",
    "message:send",
)

# Initial matrix, limited to docs/security.md §3.2. Scope (own, assigned section, department,
# university-wide) is applied by the role grant's scope and by ownership policies, not here.
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    STUDENT: (
        *_COMMON,
        "enrollment:read_own",
        "grade:read_own",
        "attendance:read_own",
        "schedule:read_own",
        "assessment:read_own",
        "material:read_enrolled",
        "recommendation:read_own",
        "enrollment:propose_own",
        "request:propose_own",
        "enrollment:write_own",
        "submission:write_own",
        "request:create_own",
        "progress:write_own",
        "forum:participate",
    ),
    INSTRUCTOR: (
        *_COMMON,
        "section:read_assigned",
        "roster:read_assigned",
        "grade:read_assigned",
        "attendance:read_assigned",
        "submission:read_assigned",
        "risk:read_assigned",
        "grade:write_draft",
        "grade:propose_draft",
        "assessment:propose",
        "announcement:propose",
        "analytics:read",
        "attendance:write_assigned",
        "assessment:write_assigned",
        "announcement:write_assigned",
        "grade:submit_final",
        "content:write_assigned",
        "question_bank:write",
        "submission:grade_assigned",
        "forum:participate",
        "forum:moderate_assigned",
    ),
    ADMIN: (
        *_COMMON,
        "user:read",
        "section:read",
        "registration:read",
        "report:run",
        "section:propose",
        "user:propose",
        "bulk:propose",
        "request:read_assigned",
        "request:propose_decision",
        "analytics:read",
        # Second-administrator approvals (security.md §5); the requester can never approve.
        "role:approve_grant",
        "bulk:approve",
        "request:decide",
        "user:write",
        "account:manage_academic",
        "catalog:write",
        "audit:read",
    ),
    DEPT_HEAD: (
        *_COMMON,
        "section:read",
        "student_record:read",
        "request:read_assigned",
        "request:propose_decision",
        "grade:approve_amendment",
        "analytics:read",
        "request:decide",
    ),
    REGISTRAR: (
        *_COMMON,
        "section:read",
        "registration:read",
        "student_record:read",
        "risk_alert:read",
        "risk_alert:propose_update",
        "risk:read",
        "request:read_assigned",
        "request:propose_decision",
        "grade:approve_amendment",
        "registration:approve_override",
        "record:approve_correction",
        "analytics:read",
        "request:decide",
        "grade:publish",
        "risk_alert:update",
        # Owner decision 2026-12-18: the Registrar manages student and instructor accounts.
        "account:manage_academic",
    ),
}

# Permissions only a human may exercise; never on an agent tool or a delegated token.
HUMAN_ONLY_PERMISSIONS = frozenset(
    {
        "grade:approve_amendment",
        "registration:approve_override",
        "record:approve_correction",
        "role:approve_grant",
        "bulk:approve",
        "ai_settings:approve_limits",
        "enrollment:write_own",
        "submission:write_own",
        "request:create_own",
        "attendance:write_assigned",
        "assessment:write_assigned",
        "announcement:write_assigned",
        "grade:submit_final",
        "grade:publish",
        "request:decide",
        "risk_alert:update",
        "user:write",
        "catalog:write",
        "audit:read",
        "account:manage_academic",
        "self:change_password",
        "content:write_assigned",
        "progress:write_own",
        "question_bank:write",
        "submission:grade_assigned",
        "forum:participate",
        "forum:moderate_assigned",
        "message:send",
    }
)

PERMISSION_CODES = frozenset(permission.code for permission in PERMISSIONS)
SERVICE_PERMISSION_CODES = frozenset(p.code for p in PERMISSIONS if p.kind == "service")
ROLE_CODES = frozenset(role.code for role in SYSTEM_ROLES)
