"""The app_worker grant matrix (docs/tasks/phase-3-database-codex.md §4.2, ADR-024).

Each Phase 3 PR adds the rows for the tables it creates. ``test_schema_conventions`` compares
these dictionaries with the database catalogue, so any grant not listed here fails CI.
"""

from __future__ import annotations

# Table-level privileges: table -> privileges.
WORKER_TABLE_GRANTS: dict[str, set[str]] = {
    # PR 2: identity (notification recipients)
    "roles": {"SELECT"},
    "user_roles": {"SELECT"},
    # PR 3: academics and scheduling (GPA cache rebuild, read only)
    "sections": {"SELECT"},
    "courses": {"SELECT"},
    "grade_scales": {"SELECT"},
    "grade_scale_entries": {"SELECT"},
    # PR 4: registration and teaching. No registration writes (waitlist promotion is an API call).
    "enrollments": {"SELECT"},
    "course_materials": {"SELECT"},
    "submission_files": {"SELECT"},
    # PR 5: GPA cache rebuild reads final grades; expiry of stale approvals (trigger-limited).
    "final_grades": {"SELECT"},
    "approvals": {"SELECT"},
    # PR 6: platform (task §4.2, §6)
    "audit_log": {"INSERT"},
    "notifications": {"INSERT"},
    "outbox": {"SELECT", "INSERT"},
    "outbox_receipts": {"SELECT", "INSERT"},
    "idempotency_keys": {"SELECT", "DELETE"},
    # PR 7: AI switches and limits; expiry of stale proposals (trigger-limited).
    "ai_settings": {"SELECT"},
    "ai_proposals": {"SELECT"},
}

# Column-level privileges: (table, privilege) -> columns.
WORKER_COLUMN_GRANTS: dict[tuple[str, str], set[str]] = {
    # PR 2: identity. No password_hash, no names (notifications are localized by locale only).
    ("users", "SELECT"): {"id", "email", "preferred_locale", "status"},
    # PR 4: record file scan results only.
    ("course_materials", "UPDATE"): {"scan_status"},
    ("submission_files", "UPDATE"): {"scan_status"},
    # PR 5: pending -> expired only (app.enforce_worker_expiry_only).
    ("approvals", "UPDATE"): {"status"},
    # PR 6: outbox processing columns only.
    ("outbox", "UPDATE"): {"processed_at", "attempts", "last_error", "available_at"},
    # PR 7: pending -> expired only (app.enforce_worker_expiry_only).
    ("ai_proposals", "UPDATE"): {"status"},
}
