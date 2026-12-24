"""Default deny (security.md §1): every Core API route declares a permission check, except the
short list of public endpoints below."""

from fastapi.routing import APIRoute

from app.core.config import API_PREFIX
from app.core.deps import current_actor
from app.main import build_router

PUBLIC = {
    ("GET", "/health"),
    ("GET", "/health/ready"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("POST", "/auth/password-reset"),  # proof of identity is the single-use reset token
}


def _has_permission_check(dependant) -> bool:
    """``require(...)``, or ``CurrentActor`` for reads open to every signed-in user (the
    catalogue: departments, programs, semesters, courses, calendar, sections)."""
    return any(
        hasattr(d.call, "required_permissions")
        or d.call is current_actor
        or _has_permission_check(d)
        for d in dependant.dependencies
    )


def _api_routes(routes):
    """APIRoutes, including those of included routers (FastAPI wraps them lazily)."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif (included := getattr(route, "original_router", None)) is not None:
            yield from _api_routes(included.routes)


def test_every_route_checks_a_permission_or_is_public() -> None:
    unchecked, routes = [], set()
    for route in _api_routes(build_router().routes):
        for method in route.methods:
            key = (method, route.path.removeprefix(API_PREFIX))
            routes.add(key)
            if key not in PUBLIC and not _has_permission_check(route.dependant):
                unchecked.append(key)
    assert unchecked == []
    assert PUBLIC <= routes  # the allowlist names real routes only
