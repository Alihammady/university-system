"""Authentication and account administration (docs/module-interfaces.md §3.1, ADR-003).

Sessions use two httpOnly cookies: a 15-minute ``access`` JWT and a rotating 7-day ``refresh``
token stored only as a SHA-256 hash. A reused (already rotated) refresh token revokes its whole
family. Five failed logins in 15 minutes lock the email for 15 minutes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text

from app.core.api import PageParams, keyset_uuid, page
from app.core.config import get_settings
from app.core.db.base import uuid7
from app.core.deps import Actor, CurrentActor, Session, load_actor, request_id, require
from app.core.errors import ApiError
from app.core.events import ROLE_GRANTED, USER_CREATED, USER_DEACTIVATED
from app.core.outbox import add_event
from app.core.permissions import ROLE_CODES
from app.core.security import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.modules.audit.service import record

router = APIRouter(tags=["identity"])
LOCKOUT_FAILURES = 5
LOCKOUT_MINUTES = 15
ROLE_HOME = ("admin", "registrar", "dept_head", "instructor", "student")


class LoginBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


def actor_view(actor: Actor) -> dict:
    roles = actor.roles
    primary = next((role for role in ROLE_HOME if role in roles), None)
    return {
        "id": actor.user_id,
        "email": actor.email,
        "full_name_en": actor.full_name_en,
        "full_name_ar": actor.full_name_ar,
        "preferred_locale": actor.locale,
        "roles": roles,
        "primary_role": primary,
        "grants": [
            {"role": g.role, "scope_type": g.scope_type, "scope_id": g.scope_id}
            for g in actor.grants
        ],
        "permissions": sorted(actor.permissions),
    }


def _set_cookies(response: Response, access: str, refresh: str) -> None:
    settings = get_settings()
    common = {"httponly": True, "samesite": "lax", "secure": settings.cookie_secure}
    response.set_cookie(
        ACCESS_COOKIE, access, max_age=settings.access_token_minutes * 60, path="/", **common
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_days * 86400,
        path="/api/v1/auth",
        **common,
    )


async def _issue(session, response: Response, user_id: UUID, family_id: UUID | None = None):
    token, token_hash = new_refresh_token()
    token_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO refresh_tokens (id, user_id, token_hash, family_id, expires_at) "
            "VALUES (:id, :user, :hash, :family, :expires)"
        ),
        {
            "id": token_id,
            "user": user_id,
            "hash": token_hash,
            "family": family_id or uuid7(),
            "expires": datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        },
    )
    _set_cookies(response, create_access_token(user_id), token)
    return token_id


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response, session: Session):
    email = body.email.lower()
    failures = await session.scalar(
        text(
            "SELECT count(*) FROM login_attempts WHERE email = :email AND NOT succeeded "
            "AND attempted_at > now() - make_interval(mins => :minutes)"
        ),
        {"email": email, "minutes": LOCKOUT_MINUTES},
    )
    if failures >= LOCKOUT_FAILURES:
        raise ApiError(429, "account_locked")
    user = (
        await session.execute(
            text(
                "SELECT id, password_hash FROM users "
                "WHERE email = :email AND status = 'active' AND deleted_at IS NULL"
            ),
            {"email": email},
        )
    ).one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password)
    ip = request.client.host if request.client else None
    await session.execute(
        text(
            "INSERT INTO login_attempts (id, email, ip, succeeded) "
            "VALUES (:id, :email, CAST(:ip AS inet), :ok)"
        ),
        {"id": uuid7(), "email": email, "ip": ip, "ok": ok},
    )
    if not ok or user is None:
        # Commit the failed attempt so the lockout counts it, then answer 401.
        await session.commit()
        raise ApiError(401, "invalid_credentials")
    await session.execute(
        text("UPDATE users SET last_login_at = now() WHERE id = :id"), {"id": user.id}
    )
    await _issue(session, response, user.id)
    await record(
        session,
        actor_user_id=user.id,
        action="auth.login",
        target_type="user",
        target_id=user.id,
        ip=ip,
        request_id=request_id(request),
    )
    actor = await load_actor(session, user.id)
    return actor_view(actor)


@router.post("/auth/refresh")
async def refresh(request: Request, response: Response, session: Session):
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise ApiError(401, "unauthenticated")
    row = (
        await session.execute(
            text(
                "SELECT id, user_id, family_id, expires_at, revoked_at FROM refresh_tokens "
                "WHERE token_hash = :hash FOR UPDATE"
            ),
            {"hash": hash_refresh_token(token)},
        )
    ).one_or_none()
    if row is None or row.expires_at <= datetime.now(UTC):
        raise ApiError(401, "unauthenticated")
    if row.revoked_at is not None:
        # Reuse of a rotated token: revoke the whole family (possible theft).
        await session.execute(
            text(
                "UPDATE refresh_tokens SET revoked_at = now() "
                "WHERE family_id = :family AND revoked_at IS NULL"
            ),
            {"family": row.family_id},
        )
        await session.commit()
        raise ApiError(401, "unauthenticated")
    actor = await load_actor(session, row.user_id)
    if actor is None:
        raise ApiError(401, "unauthenticated")
    new_id = await _issue(session, response, row.user_id, row.family_id)
    await session.execute(
        text("UPDATE refresh_tokens SET revoked_at = now(), replaced_by = :new WHERE id = :id"),
        {"new": new_id, "id": row.id},
    )
    return actor_view(actor)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response, session: Session):
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        await session.execute(
            text(
                "UPDATE refresh_tokens SET revoked_at = now() WHERE family_id = ("
                "SELECT family_id FROM refresh_tokens WHERE token_hash = :hash) "
                "AND revoked_at IS NULL"
            ),
            {"hash": hash_refresh_token(token)},
        )
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    response.status_code = 204
    return response


@router.get("/me")
async def me(actor: Actor = require("self:read")):
    return actor_view(actor)


class LocaleBody(BaseModel):
    preferred_locale: Literal["en", "ar"]


@router.patch("/me")
async def update_me(body: LocaleBody, session: Session, actor: Actor = require("self:read")):
    await session.execute(
        text("UPDATE users SET preferred_locale = :locale WHERE id = :id"),
        {"locale": body.preferred_locale, "id": actor.user_id},
    )
    return {"preferred_locale": body.preferred_locale}


# --- Administration ------------------------------------------------------------------------


@router.get("/users")
async def list_users(
    session: Session,
    q: str | None = None,
    role: str | None = None,
    params: PageParams = Depends(),
    actor: Actor = require("user:read"),
):
    after = keyset_uuid(params)
    rows = await session.execute(
        text(
            "SELECT u.id, u.email, u.full_name_en, u.full_name_ar, u.status, u.last_login_at, "
            "COALESCE(array_agg(DISTINCT r.code) FILTER (WHERE r.code IS NOT NULL), '{}') "
            "AS roles FROM users u LEFT JOIN user_roles ur ON ur.user_id = u.id "
            "LEFT JOIN roles r ON r.id = ur.role_id "
            "WHERE u.deleted_at IS NULL AND (CAST(:after AS uuid) IS NULL OR u.id > :after) "
            "AND (CAST(:q AS text) IS NULL OR u.email ILIKE '%' || :q || '%' "
            "     OR u.full_name_en ILIKE '%' || :q || '%' "
            "     OR u.full_name_ar ILIKE '%' || :q || '%') "
            "GROUP BY u.id HAVING CAST(:role AS text) IS NULL OR :role = ANY(array_agg(r.code)) "
            "ORDER BY u.id LIMIT :limit"
        ),
        {"after": after, "q": q or None, "role": role or None, "limit": params.limit + 1},
    )
    return page([dict(r._mapping) for r in rows], params, ("id",))


class CreateUserBody(BaseModel):
    email: EmailStr
    full_name_en: str = Field(min_length=1, max_length=200)
    full_name_ar: str | None = Field(None, max_length=200)
    role: Literal["student", "instructor", "admin", "registrar"]
    password: str = Field(min_length=10, max_length=256)
    preferred_locale: Literal["en", "ar"] = "en"
    program_id: UUID | None = None
    department_id: UUID | None = None


@router.post("/users", status_code=201)
async def create_user(
    body: CreateUserBody, request: Request, session: Session, actor: Actor = require("user:write")
):
    email = body.email.lower()
    if await session.scalar(text("SELECT 1 FROM users WHERE email = :e"), {"e": email}):
        raise ApiError(409, "email_taken")
    user_id = uuid7()
    await session.execute(
        text(
            "INSERT INTO users (id, email, password_hash, full_name_en, full_name_ar, "
            "preferred_locale, created_by) VALUES (:id, :email, :hash, :en, :ar, :locale, :by)"
        ),
        {
            "id": user_id,
            "email": email,
            "hash": hash_password(body.password),
            "en": body.full_name_en,
            "ar": body.full_name_ar,
            "locale": body.preferred_locale,
            "by": actor.user_id,
        },
    )
    number = f"U{str(user_id.int)[-8:]}"
    if body.role == "student":
        await session.execute(
            text(
                "INSERT INTO student_profiles (user_id, student_number, program_id) "
                "VALUES (:id, :number, :program)"
            ),
            {"id": user_id, "number": number, "program": body.program_id},
        )
    elif body.role == "instructor":
        await session.execute(
            text(
                "INSERT INTO instructor_profiles (user_id, employee_number, department_id) "
                "VALUES (:id, :number, :dept)"
            ),
            {"id": user_id, "number": f"E{number}", "dept": body.department_id},
        )
    else:
        await session.execute(
            text("INSERT INTO staff_profiles (user_id, employee_number) VALUES (:id, :number)"),
            {"id": user_id, "number": f"S{number}"},
        )
    await _grant(session, actor, user_id, body.role, None, request)
    add_event(session, USER_CREATED, ("user", user_id), {"role": body.role}, actor_id=actor.user_id)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="user.create",
        target_type="user",
        target_id=user_id,
        after={"email": email, "role": body.role},
        request_id=request_id(request),
    )
    return {"id": user_id, "email": email, "role": body.role}


async def _grant(session, actor: Actor, user_id: UUID, role: str, scope_id, request) -> None:
    await session.execute(
        text(
            "INSERT INTO user_roles (id, user_id, role_id, scope_type, scope_id, is_primary, "
            "granted_by) SELECT :id, :user, r.id, :scope_type, :scope_id, "
            "NOT EXISTS (SELECT 1 FROM user_roles WHERE user_id = :user), :by "
            "FROM roles r WHERE r.code = :role"
        ),
        {
            "id": uuid7(),
            "user": user_id,
            "role": role,
            "by": actor.user_id,
            "scope_type": "department" if scope_id else "global",
            "scope_id": scope_id,
        },
    )
    add_event(session, ROLE_GRANTED, ("user", user_id), {"role": role}, actor_id=actor.user_id)


class GrantBody(BaseModel):
    role: Literal["student", "instructor", "dept_head"]
    department_id: UUID | None = None


@router.post("/users/{user_id}/roles", status_code=201)
async def grant_role(
    user_id: UUID,
    body: GrantBody,
    request: Request,
    session: Session,
    actor: Actor = require("user:write"),
):
    """Grant a non-privileged role. Admin and Registrar grants need a second administrator
    (``role.grant_privileged`` approval, security.md §5) and are not offered here."""
    if body.role not in ROLE_CODES:
        raise ApiError(422, "validation_failed")
    if body.role == "dept_head" and body.department_id is None:
        raise ApiError(422, "validation_failed", "A Department Head grant needs a department.")
    if not await session.scalar(text("SELECT 1 FROM users WHERE id = :id"), {"id": user_id}):
        raise ApiError(404, "not_found")
    await _grant(session, actor, user_id, body.role, body.department_id, request)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="role.grant",
        target_type="user",
        target_id=user_id,
        after=body.model_dump(mode="json"),
        request_id=request_id(request),
    )
    return {"user_id": user_id, "role": body.role}


class StatusBody(BaseModel):
    status: Literal["active", "deactivated"]


@router.patch("/users/{user_id}")
async def set_user_status(
    user_id: UUID,
    body: StatusBody,
    request: Request,
    session: Session,
    actor: Actor = require("user:write"),
):
    if user_id == actor.user_id:
        raise ApiError(409, "invalid_state", "You cannot change your own account status.")
    before = await session.scalar(
        text("SELECT status FROM users WHERE id = :id AND deleted_at IS NULL"), {"id": user_id}
    )
    if before is None:
        raise ApiError(404, "not_found")
    await session.execute(
        text("UPDATE users SET status = :status, updated_by = :by WHERE id = :id"),
        {"status": body.status, "by": actor.user_id, "id": user_id},
    )
    if body.status == "deactivated":
        await session.execute(
            text(
                "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = :id "
                "AND revoked_at IS NULL"
            ),
            {"id": user_id},
        )
        add_event(session, USER_DEACTIVATED, ("user", user_id), {}, actor_id=actor.user_id)
    await record(
        session,
        actor_user_id=actor.user_id,
        action="user.status",
        target_type="user",
        target_id=user_id,
        before={"status": before},
        after={"status": body.status},
        request_id=request_id(request),
    )
    return {"id": user_id, "status": body.status}


@router.get("/me/notifications")
async def my_notifications(session: Session, actor: Actor = require("notification:read_own")):
    from app.modules.notifications.service import list_for

    return {"items": await list_for(session, actor.user_id)}


@router.post("/me/notifications/read", status_code=204)
async def read_notifications(
    session: Session, response: Response, actor: Actor = require("notification:read_own")
):
    from app.modules.notifications.service import mark_read

    await mark_read(session, actor.user_id, None)
    response.status_code = 204
    return response


__all__ = ["router", "CurrentActor"]
