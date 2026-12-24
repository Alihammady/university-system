"""Request dependencies: one database transaction per request, the signed-in actor, permissions.

Every route that touches academic data depends on :func:`require`, which loads the actor and
sets the transaction-local RLS context (``app.current_user_id``, ``app.current_roles``) before
any query runs. Row-level security is the second line of defence behind service checks.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db.context import RLSContext, set_rls_context
from app.core.errors import ApiError
from app.core.security import ACCESS_COOKIE, decode_access_token


@dataclass(frozen=True, slots=True)
class Grant:
    role: str
    scope_type: str
    scope_id: UUID | None


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UUID
    email: str
    full_name_en: str
    full_name_ar: str | None
    locale: str
    grants: tuple[Grant, ...]
    permissions: frozenset[str]

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(sorted({grant.role for grant in self.grants}))

    def has_role(self, role: str) -> bool:
        return any(grant.role == role for grant in self.grants)

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def department_scope(self, role: str) -> set[UUID] | None:
        """Departments this role covers, or ``None`` when it is granted university-wide."""
        departments: set[UUID] = set()
        for grant in self.grants:
            if grant.role != role:
                continue
            if grant.scope_type == "global":
                return None
            if grant.scope_type == "department" and grant.scope_id:
                departments.add(grant.scope_id)
        return departments


def session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.session_factory


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One transaction per request: committed on success, rolled back on any error."""
    async with session_factory(request)() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


Session = Annotated[AsyncSession, Depends(get_session)]


def request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or str(uuid.uuid4())


async def load_actor(session: AsyncSession, user_id: UUID) -> Actor | None:
    user = (
        await session.execute(
            text(
                "SELECT id, email, full_name_en, full_name_ar, preferred_locale FROM users "
                "WHERE id = :id AND status = 'active' AND deleted_at IS NULL"
            ),
            {"id": user_id},
        )
    ).one_or_none()
    if user is None:
        return None
    grants = (
        await session.execute(
            text(
                "SELECT r.code, ur.scope_type, ur.scope_id FROM user_roles ur "
                "JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = :id "
                "AND (ur.expires_at IS NULL OR ur.expires_at > now()) "
                "ORDER BY ur.is_primary DESC, r.code"
            ),
            {"id": user_id},
        )
    ).all()
    permissions = (
        await session.execute(
            text(
                "SELECT DISTINCT p.code FROM user_roles ur "
                "JOIN role_permissions rp ON rp.role_id = ur.role_id "
                "JOIN permissions p ON p.id = rp.permission_id "
                "WHERE ur.user_id = :id AND (ur.expires_at IS NULL OR ur.expires_at > now())"
            ),
            {"id": user_id},
        )
    ).scalars()
    return Actor(
        user_id=user.id,
        email=user.email,
        full_name_en=user.full_name_en,
        full_name_ar=user.full_name_ar,
        locale=user.preferred_locale,
        grants=tuple(Grant(code, scope_type, scope_id) for code, scope_type, scope_id in grants),
        permissions=frozenset(permissions),
    )


async def current_actor(request: Request, session: Session) -> Actor:
    token = request.cookies.get(ACCESS_COOKIE)
    authorization = request.headers.get("authorization", "")
    if not token and authorization.lower().startswith("bearer "):
        token = authorization[7:]
    claims = decode_access_token(token) if token else None
    if claims is None:
        raise ApiError(401, "unauthenticated")
    actor = await load_actor(session, UUID(claims["sub"]))
    if actor is None:
        raise ApiError(401, "unauthenticated")
    global_roles = {g.role for g in actor.grants if g.scope_type == "global"} & set(actor.roles)
    await set_rls_context(
        session,
        RLSContext(
            user_id=actor.user_id,
            roles=actor.roles,
            global_roles=tuple(sorted(global_roles)),
            request_id=request_id(request),
        ),
    )
    request.state.actor = actor
    return actor


CurrentActor = Annotated[Actor, Depends(current_actor)]


def require(*permissions: str):
    """Route dependency: the actor must hold at least one of ``permissions``."""

    async def dependency(actor: CurrentActor) -> Actor:
        if permissions and not any(actor.has(permission) for permission in permissions):
            raise ApiError(403, "forbidden")
        return actor

    dependency.required_permissions = permissions  # read by the route permission test
    return Depends(dependency)
