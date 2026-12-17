"""Generic approvals engine (docs/module-interfaces.md §3.7, security.md §5, Q-02).

The approver must hold the policy's ``approver_permission`` and can never be the requester
(also enforced by the database). A Department Head approves grade amendments only for courses
of their own department. Approving applies the change in the same transaction.
"""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import APPROVAL_DECIDED, APPROVAL_REQUESTED, GRADE_AMENDED
from app.core.outbox import add_event
from app.modules.audit.service import record
from app.modules.notifications.service import notify
from app.modules.registration import service as registration

router = APIRouter(tags=["approvals"])

APPROVAL_SELECT = """
SELECT a.id, a.operation, a.target_type, a.target_id, a.payload, a.status, a.reason,
       a.created_at, a.expires_at, a.decided_at, a.requested_by, p.approver_permission,
       ru.full_name_en AS requested_by_name, du.full_name_en AS decided_by_name,
       CASE a.target_type
         WHEN 'grade_change_request' THEN (
           SELECT json_build_object('course_code', c.code, 'student', su.full_name_en,
             'current_letter', g.letter, 'current_score', g.numeric_score,
             'proposed_letter', r.proposed_letter, 'proposed_score', r.proposed_score,
             'reason', r.reason, 'department_id', c.department_id)
           FROM grade_change_requests r JOIN final_grades g ON g.id = r.final_grade_id
           JOIN enrollments e ON e.id = g.enrollment_id JOIN sections s ON s.id = e.section_id
           JOIN courses c ON c.id = s.course_id JOIN users su ON su.id = e.student_user_id
           WHERE r.id = a.target_id)
         WHEN 'section' THEN (
           SELECT json_build_object('course_code', c.code, 'section_code', s.section_code,
             'capacity', s.capacity, 'enrolled', s.enrolled_count,
             'student', (SELECT full_name_en FROM users
                         WHERE id = CAST(a.payload ->> 'student_user_id' AS uuid)))
           FROM sections s JOIN courses c ON c.id = s.course_id WHERE s.id = a.target_id)
       END AS summary
FROM approvals a
JOIN approval_policies p ON p.operation = a.operation
JOIN users ru ON ru.id = a.requested_by
LEFT JOIN users du ON du.id = a.decided_by
"""


@router.get("/approvals")
async def list_approvals(
    session: Session,
    status: Literal["pending", "approved", "rejected", "expired"] = "pending",
    actor: Actor = require(),
):
    permissions = sorted(actor.permissions)
    rows = await session.execute(
        text(
            APPROVAL_SELECT + " WHERE a.status = :status AND "
            "(p.approver_permission = ANY(:perms) OR a.requested_by = :u) "
            "ORDER BY a.created_at DESC LIMIT 100"
        ),
        {"status": status, "perms": permissions, "u": actor.user_id},
    )
    items = []
    for row in rows:
        item = dict(row._mapping)
        item["can_decide"] = (
            item["status"] == "pending"
            and item["requested_by"] != actor.user_id
            and actor.has(item["approver_permission"] or "")
        )
        items.append(item)
    return {"items": items}


class OverrideBody(BaseModel):
    section_id: UUID
    student_user_id: UUID
    reason: str = Field(min_length=5, max_length=1000)


@router.post("/approvals/registration-overrides", status_code=201)
async def request_override(
    body: OverrideBody,
    request: Request,
    session: Session,
    actor: Actor = require("registration:read"),
):
    """Ask the Registrar to enroll a student beyond capacity (``registration.override``)."""
    exists = await session.scalar(
        text("SELECT 1 FROM sections WHERE id = :s"), {"s": body.section_id}
    )
    is_student = await session.scalar(
        text("SELECT 1 FROM student_profiles WHERE user_id = :u"), {"u": body.student_user_id}
    )
    if not exists or not is_student:
        raise ApiError(404, "not_found")
    approval_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO approvals (id, operation, target_type, target_id, payload, requested_by) "
            "VALUES (:id, 'registration.override', 'section', :t, CAST(:p AS jsonb), :by)"
        ),
        {
            "id": approval_id,
            "t": body.section_id,
            "by": actor.user_id,
            "p": json.dumps({"student_user_id": str(body.student_user_id), "reason": body.reason}),
        },
    )
    add_event(
        session,
        APPROVAL_REQUESTED,
        ("approval", approval_id),
        {"operation": "registration.override"},
        actor_id=actor.user_id,
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="approval.request",
        target_type="approval",
        target_id=approval_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return {"id": approval_id}


class DecisionBody(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(None, max_length=2000)


async def _apply_grade_amendment(session, change_id: UUID, actor: Actor) -> None:
    change = (
        await session.execute(
            text(
                "SELECT r.id, r.final_grade_id, r.proposed_score, r.proposed_letter, "
                "g.enrollment_id, g.version, c.department_id FROM grade_change_requests r "
                "JOIN final_grades g ON g.id = r.final_grade_id "
                "JOIN enrollments e ON e.id = g.enrollment_id "
                "JOIN sections s ON s.id = e.section_id JOIN courses c ON c.id = s.course_id "
                "WHERE r.id = :id AND r.status = 'pending' FOR UPDATE OF r"
            ),
            {"id": change_id},
        )
    ).one_or_none()
    if change is None:
        raise ApiError(409, "invalid_state")
    if actor.has_role("dept_head") and not actor.has_role("registrar"):
        scope = actor.department_scope("dept_head")
        if scope is not None and change.department_id not in scope:
            raise ApiError(403, "forbidden")
    points = await session.scalar(
        text(
            "SELECT e.grade_points FROM grade_scale_entries e JOIN grade_scales s "
            "ON s.id = e.grade_scale_id WHERE s.name = 'default_4_0' AND e.letter = :l"
        ),
        {"l": change.proposed_letter},
    )
    await session.execute(
        text("UPDATE grade_change_requests SET status = 'approved' WHERE id = :id"),
        {"id": change_id},
    )
    await session.execute(
        text("SELECT set_config('app.grade_amendment_id', :id, true)"), {"id": str(change_id)}
    )
    await session.execute(
        text("UPDATE final_grades SET status = 'superseded' WHERE id = :id"),
        {"id": change.final_grade_id},
    )
    new_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO final_grades (id, enrollment_id, version, numeric_score, letter, "
            "grade_points, status, published_at, published_by, amendment_id) VALUES (:id, :e, "
            ":v, :score, :letter, :points, 'published', now(), :by, :change)"
        ),
        {
            "id": new_id,
            "e": change.enrollment_id,
            "v": change.version + 1,
            "score": change.proposed_score,
            "letter": change.proposed_letter,
            "points": points,
            "by": actor.user_id,
            "change": change_id,
        },
    )
    await session.execute(text("SELECT set_config('app.grade_amendment_id', '', true)"))
    await session.execute(
        text("UPDATE grade_change_requests SET status = 'applied' WHERE id = :id"),
        {"id": change_id},
    )
    student = await session.scalar(
        text("SELECT student_user_id FROM enrollments WHERE id = :e"), {"e": change.enrollment_id}
    )
    add_event(
        session,
        GRADE_AMENDED,
        ("final_grade", new_id),
        {"version": change.version + 1},
        actor_id=actor.user_id,
    )
    await notify(session, student, "grade.amended", {"letter": change.proposed_letter})


async def _apply_override(session, approval, actor: Actor) -> None:
    student = UUID(approval.payload["student_user_id"])
    section = await registration.lock_section(session, approval.target_id)
    already = await session.scalar(
        text(
            "SELECT 1 FROM enrollments WHERE student_user_id = :u AND section_id = :s "
            "AND status = 'enrolled'"
        ),
        {"u": student, "s": section.id},
    )
    if already:
        raise ApiError(409, "already_enrolled")
    if section.enrolled_count >= section.capacity:
        await session.execute(
            text("UPDATE sections SET capacity = enrolled_count + 1 WHERE id = :s"),
            {"s": section.id},
        )
    await registration._insert_enrollment(session, student, section.id, "override")
    await session.execute(
        text(
            "UPDATE waitlist_entries SET status = 'promoted' WHERE section_id = :s "
            "AND student_user_id = :u AND status = 'active'"
        ),
        {"s": section.id, "u": student},
    )
    await notify(
        session, student, "registration.override_approved", {"section_id": str(section.id)}
    )


@router.post("/approvals/{approval_id}/decision")
async def decide(
    approval_id: UUID,
    body: DecisionBody,
    request: Request,
    session: Session,
    actor: Actor = require(),
):
    approval = (
        await session.execute(
            text(
                "SELECT a.*, p.approver_permission FROM approvals a "
                "JOIN approval_policies p ON p.operation = a.operation "
                "WHERE a.id = :id FOR UPDATE OF a"
            ),
            {"id": approval_id},
        )
    ).one_or_none()
    if approval is None:
        raise ApiError(404, "not_found")
    if not actor.has(approval.approver_permission or ""):
        raise ApiError(403, "forbidden")
    if approval.requested_by == actor.user_id:
        raise ApiError(403, "self_approval")
    if approval.status != "pending":
        raise ApiError(409, "invalid_state")
    expired = await session.scalar(
        text("SELECT expires_at < now() FROM approvals WHERE id = :id"), {"id": approval_id}
    )
    if expired:
        raise ApiError(409, "invalid_state", "This approval has expired.")
    if body.decision == "reject" and not body.reason:
        raise ApiError(422, "validation_failed", "A reason is required to reject.")
    if body.decision == "approve":
        if approval.operation == "grade.amend":
            await _apply_grade_amendment(session, approval.target_id, actor)
        elif approval.operation == "registration.override":
            await _apply_override(session, approval, actor)
    elif approval.operation == "grade.amend":
        await session.execute(
            text("UPDATE grade_change_requests SET status = 'rejected' WHERE id = :id"),
            {"id": approval.target_id},
        )
    status = "approved" if body.decision == "approve" else "rejected"
    await session.execute(
        text(
            "UPDATE approvals SET status = :status, decided_by = :by, decided_at = now(), "
            "reason = :reason WHERE id = :id"
        ),
        {"status": status, "by": actor.user_id, "reason": body.reason, "id": approval_id},
    )
    add_event(
        session,
        APPROVAL_DECIDED,
        ("approval", approval_id),
        {"operation": approval.operation, "status": status},
        actor_id=actor.user_id,
    )
    await notify(
        session,
        approval.requested_by,
        "approval.decided",
        {"operation": approval.operation, "status": status},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action=f"approval.{status}",
        target_type="approval",
        target_id=approval_id,
        after={"operation": approval.operation, "reason": body.reason},
        request_id=request_id(request),
    )
    return {"id": approval_id, "status": status}
