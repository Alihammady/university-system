"""Seeded request routes (task §5.8, requirements §3.6). Data, edited in the database."""

from __future__ import annotations

from app.modules.requests.models import REQUEST_TYPES

# Registrar first; a Department Head step where academic judgement is needed.
DEPT_HEAD_STEP_TYPES = ("prerequisite_waiver", "grade_review")

REQUEST_ROUTES: tuple[tuple[str, int, str], ...] = tuple(
    (request_type, step_no, role)
    for request_type in REQUEST_TYPES
    for step_no, role in enumerate(
        ("registrar", "dept_head") if request_type in DEPT_HEAD_STEP_TYPES else ("registrar",),
        start=1,
    )
)
