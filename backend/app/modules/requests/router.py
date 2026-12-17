"""Academic requests and their routing (requirements §3.6, ADR-019: no advisor role).

Routes are data (``request_routes``): the Registrar is the first step, with a Department Head
step for academic-judgement types. A Department Head sees and decides only requests of
students in their department scope.
"""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.api import Idempotency
from app.core.db.base import uuid7
from app.core.deps import Actor, Session, request_id, require
from app.core.errors import ApiError
from app.core.events import REQUEST_DECIDED, REQUEST_FORWARDED, REQUEST_SUBMITTED
from app.core.outbox import add_event
from app.modules.audit.service import record
from app.modules.notifications.service import notify, notify_role
from app.modules.requests.models import REQUEST_TYPES

router = APIRouter(tags=["requests"])
STAFF_ROLES = ("registrar", "dept_head", "admin")

REQUEST_SELECT = """
SELECT r.id, r.type, r.payload, r.status, r.current_step, r.created_at, r.updated_at,
       u.full_name_en AS student_name_en, u.full_name_ar AS student_name_ar,
       p.student_number, pr.department_id,
       cs.assignee_role AS current_role,
       (SELECT json_agg(json_build_object('step_no', st.step_no, 'assignee_role',
          st.assignee_role, 'decision', st.decision, 'comment', st.comment,
          'decided_at', st.decided_at) ORDER BY st.step_no)
          FROM request_steps st WHERE st.request_id = r.id) AS steps
FROM academic_requests r
JOIN users u ON u.id = r.student_user_id
LEFT JOIN student_profiles p ON p.user_id = u.id
LEFT JOIN programs pr ON pr.id = p.program_id
LEFT JOIN request_steps cs ON cs.request_id = r.id AND cs.step_no = r.current_step
"""


class RequestBody(BaseModel):
    type: Literal[REQUEST_TYPES]  # type: ignore[valid-type]
    reason: str = Field(min_length=5, max_length=4000)
    section_id: UUID | None = None


@router.post("/requests", status_code=201)
async def create_request(
    body: RequestBody,
    request: Request,
    response: Response,
    session: Session,
    actor: Actor = require("request:create_own"),
):
    """Submit an academic request. Requires ``Idempotency-Key`` (ADR-020)."""
    idempotency = Idempotency(session, actor.user_id, request, body.model_dump(mode="json"))
    stored = await idempotency.replay()
    if stored is not None:
        response.status_code = stored[0]
        return stored[1]
    first_role = await session.scalar(
        text(
            "SELECT assignee_role FROM request_routes WHERE request_type = :t "
            "ORDER BY step_no LIMIT 1"
        ),
        {"t": body.type},
    )
    if first_role is None:
        raise ApiError(409, "invalid_state", "This request type has no route.")
    request_id_ = uuid7()
    payload = {"reason": body.reason}
    if body.section_id:
        payload["section_id"] = str(body.section_id)
    await session.execute(
        text(
            "INSERT INTO academic_requests (id, student_user_id, type, payload, status, "
            "current_step, created_by) VALUES (:id, :u, :t, CAST(:p AS jsonb), 'submitted', 1, :u)"
        ),
        {"id": request_id_, "u": actor.user_id, "t": body.type, "p": json.dumps(payload)},
    )
    await session.execute(
        text(
            "INSERT INTO request_steps (id, request_id, step_no, assignee_role) "
            "VALUES (:id, :r, 1, :role)"
        ),
        {"id": uuid7(), "r": request_id_, "role": first_role},
    )
    add_event(
        session,
        REQUEST_SUBMITTED,
        ("request", request_id_),
        {"type": body.type},
        actor_id=actor.user_id,
    )
    await notify_role(
        session,
        first_role,
        "request.submitted",
        {"request_id": str(request_id_), "type": body.type},
    )
    await record(
        session,
        actor_user_id=actor.user_id,
        action="request.create",
        target_type="request",
        target_id=request_id_,
        after={"type": body.type},
        request_id=request_id(request),
    )
    return await idempotency.store(201, {"id": request_id_, "status": "submitted"})


@router.get("/me/requests")
async def my_requests(session: Session, actor: Actor = require("request:create_own")):
    rows = await session.execute(
        text(REQUEST_SELECT + " WHERE r.student_user_id = :u ORDER BY r.created_at DESC"),
        {"u": actor.user_id},
    )
    return {"items": [dict(r._mapping) for r in rows]}


def _can_act(actor: Actor, role: str | None, department_id: UUID | None) -> bool:
    if role is None or not actor.has_role(role):
        return False
    scope = actor.department_scope(role)
    return scope is None or department_id in scope


@router.get("/requests")
async def request_queue(
    session: Session,
    status: Literal["open", "closed"] = "open",
    actor: Actor = require("request:read_assigned"),
):
    roles = [role for role in actor.roles if role in STAFF_ROLES]
    statuses = (
        ("submitted", "in_review", "needs_information")
        if status == "open"
        else ("approved", "rejected", "withdrawn")
    )
    rows = await session.execute(
        text(
            REQUEST_SELECT + " WHERE r.status = ANY(:statuses) "
            "AND (cs.assignee_role = ANY(:roles) OR :admin) ORDER BY r.created_at"
        ),
        {"statuses": list(statuses), "roles": roles, "admin": actor.has_role("admin")},
    )
    items = []
    for row in rows:
        item = dict(row._mapping)
        if actor.has_role("admin") and not actor.has_role(item["current_role"] or ""):
            item["can_decide"] = False
        else:
            if not _can_act(actor, item["current_role"], item["department_id"]):
                continue
            item["can_decide"] = status == "open" and item["status"] != "needs_information"
        items.append(item)
    return {"items": items}


class StepDecision(BaseModel):
    decision: Literal["approve", "reject", "return_for_information"]
    comment: str | None = Field(None, max_length=2000)


@router.post("/requests/{request_uuid}/decision")
async def decide_request(
    request_uuid: UUID,
    body: StepDecision,
    request: Request,
    session: Session,
    actor: Actor = require("request:decide"),
):
    row = (
        await session.execute(
            text(REQUEST_SELECT + " WHERE r.id = :id FOR UPDATE OF r"), {"id": request_uuid}
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    if row.status not in ("submitted", "in_review"):
        raise ApiError(409, "invalid_state")
    if not _can_act(actor, row.current_role, row.department_id):
        raise ApiError(403, "forbidden")
    if body.decision != "approve" and not body.comment:
        raise ApiError(422, "validation_failed", "A comment is required for this decision.")
    next_role = await session.scalar(
        text("SELECT assignee_role FROM request_routes WHERE request_type = :t AND step_no = :n"),
        {"t": row.type, "n": row.current_step + 1},
    )
    step_decision = body.decision
    if body.decision == "approve" and next_role:
        step_decision = "forward"
    await session.execute(
        text(
            "UPDATE request_steps SET decision = :d, comment = :c, decided_at = now(), "
            "assignee_user_id = :u WHERE request_id = :r AND step_no = :n"
        ),
        {
            "d": step_decision,
            "c": body.comment,
            "u": actor.user_id,
            "r": request_uuid,
            "n": row.current_step,
        },
    )
    if step_decision == "forward":
        status, step = "in_review", row.current_step + 1
        await session.execute(
            text(
                "INSERT INTO request_steps (id, request_id, step_no, assignee_role) "
                "VALUES (:id, :r, :n, :role)"
            ),
            {"id": uuid7(), "r": request_uuid, "n": step, "role": next_role},
        )
        add_event(
            session,
            REQUEST_FORWARDED,
            ("request", request_uuid),
            {"to": next_role},
            actor_id=actor.user_id,
        )
        await notify_role(
            session,
            next_role,
            "request.forwarded",
            {"request_id": str(request_uuid), "type": row.type},
        )
    else:
        status = {
            "approve": "approved",
            "reject": "rejected",
            "return_for_information": "needs_information",
        }[body.decision]
        step = row.current_step
        add_event(
            session,
            REQUEST_DECIDED,
            ("request", request_uuid),
            {"status": status},
            actor_id=actor.user_id,
        )
    await session.execute(
        text("UPDATE academic_requests SET status = :s, current_step = :n WHERE id = :id"),
        {"s": status, "n": step, "id": request_uuid},
    )
    student = await session.scalar(
        text("SELECT student_user_id FROM academic_requests WHERE id = :id"), {"id": request_uuid}
    )
    await notify(session, student, "request.updated", {"type": row.type, "status": status})
    await record(
        session,
        actor_user_id=actor.user_id,
        action=f"request.{step_decision}",
        target_type="request",
        target_id=request_uuid,
        after={"status": status, "comment": body.comment},
        request_id=request_id(request),
    )
    return {"id": request_uuid, "status": status}


class InfoBody(BaseModel):
    response: str = Field(min_length=1, max_length=4000)


@router.post("/requests/{request_uuid}/respond")
async def respond(
    request_uuid: UUID,
    body: InfoBody,
    request: Request,
    session: Session,
    actor: Actor = require("request:create_own"),
):
    """The student answers a 'needs information' return; the request goes back to its step."""
    row = (
        await session.execute(
            text(
                "SELECT id, status, payload, current_step FROM academic_requests "
                "WHERE id = :id AND student_user_id = :u FOR UPDATE"
            ),
            {"id": request_uuid, "u": actor.user_id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found")
    if row.status != "needs_information":
        raise ApiError(409, "invalid_state")
    payload = dict(row.payload or {})
    payload.setdefault("responses", []).append(body.response)
    role = await session.scalar(
        text("SELECT assignee_role FROM request_steps WHERE request_id = :r AND step_no = :n"),
        {"r": request_uuid, "n": row.current_step},
    )
    await session.execute(
        text(
            "UPDATE request_steps SET decision = NULL, decided_at = NULL "
            "WHERE request_id = :r AND step_no = :n"
        ),
        {"r": request_uuid, "n": row.current_step},
    )
    await session.execute(
        text(
            "UPDATE academic_requests SET status = 'in_review', payload = CAST(:p AS jsonb) "
            "WHERE id = :id"
        ),
        {"p": json.dumps(payload), "id": request_uuid},
    )
    if role:
        await notify_role(session, role, "request.updated", {"request_id": str(request_uuid)})
    await record(
        session,
        actor_user_id=actor.user_id,
        action="request.respond",
        target_type="request",
        target_id=request_uuid,
        request_id=request_id(request),
    )
    return {"id": request_uuid, "status": "in_review"}
