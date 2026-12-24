"""Transaction-local PostgreSQL settings consumed by later RLS policies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ActorKind = Literal["human", "agent_assisted", "system"]


@dataclass(frozen=True, slots=True)
class RLSContext:
    user_id: UUID | None = None
    roles: tuple[str, ...] = ()
    actor_kind: ActorKind = "human"
    request_id: str | None = None
    agent_task_id: str | None = None
    grade_amendment_id: UUID | None = None
    # Roles held with university-wide scope. Row-level security checks them first, so staff
    # with a global grant skip the per-row department lookup (migration 0012).
    global_roles: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.actor_kind not in {"human", "agent_assisted", "system"}:
            raise ValueError("actor_kind must be human, agent_assisted, or system")
        if any(not role or "," in role for role in self.roles):
            raise ValueError("roles must be non-empty role codes without commas")
        if not set(self.global_roles) <= set(self.roles):
            raise ValueError("global_roles must be a subset of roles")


async def set_rls_context(session: AsyncSession, context: RLSContext) -> None:
    """Set the identity and tracing context for the current transaction only.

    ``set_config(..., true)`` has the same transaction-local scope as ``SET LOCAL``. PostgreSQL
    restores the previous values at commit or rollback, so pooled connections do not retain a
    caller's identity.
    """
    await session.execute(
        text(
            """
            SELECT
                set_config('app.current_user_id', :user_id, true),
                set_config('app.current_roles', :roles, true),
                set_config('app.global_roles', :global_roles, true),
                set_config('app.actor_kind', :actor_kind, true),
                set_config('app.request_id', :request_id, true),
                set_config('app.agent_task_id', :agent_task_id, true),
                set_config('app.grade_amendment_id', :grade_amendment_id, true)
            """
        ),
        {
            "user_id": str(context.user_id) if context.user_id else "",
            "roles": ",".join(context.roles),
            "global_roles": ",".join(context.global_roles),
            "actor_kind": context.actor_kind,
            "request_id": context.request_id or "",
            "agent_task_id": context.agent_task_id or "",
            "grade_amendment_id": (
                str(context.grade_amendment_id) if context.grade_amendment_id else ""
            ),
        },
    )
