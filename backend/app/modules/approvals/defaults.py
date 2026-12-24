"""Seeded approval policies (task §8.2, Q-02, docs/security.md §5). Data, edited in the database."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PolicyDefault:
    operation: str
    mode: str
    approver_permission: str | None
    notify_roles: tuple[str, ...]
    description: str

    @property
    def min_approvers(self) -> int:
        return 0 if self.mode == "automatic" else 1


APPROVAL_POLICIES: tuple[PolicyDefault, ...] = (
    PolicyDefault(
        "grade.final_approval", "automatic", None, (),
        "Q-02(a): final grade submission is approved automatically.",
    ),
    PolicyDefault(
        "grade.amend", "single", "grade:approve_amendment", ("registrar",),
        "Q-02(b): Department Head of the course's department (or Registrar) approves; the "
        "Registrar is notified.",
    ),
    PolicyDefault(
        "registration.override", "single", "registration:approve_override", (),
        "Registrar approves capacity, prerequisite or late-add overrides.",
    ),
    PolicyDefault(
        "record.correct", "single", "record:approve_correction", (),
        "Registrar approves academic record corrections.",
    ),
    PolicyDefault(
        "role.grant_privileged", "two_person", "role:approve_grant", (),
        "A second administrator approves admin, registrar or dept_head grants.",
    ),
    PolicyDefault(
        "bulk.operation", "two_person", "bulk:approve", (),
        "A second administrator approves a bulk import or update after the dry-run diff.",
    ),
    PolicyDefault(
        "ai_settings.change_limits", "single", "ai_settings:approve_limits", (),
        "The owner or a designated approver approves AI spend limit changes.",
    ),
)  # fmt: skip
