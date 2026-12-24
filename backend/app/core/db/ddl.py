"""SQL helpers for migrations: grants that tolerate the optional ``app_readonly`` role."""

from __future__ import annotations

import re

_ROLE = re.compile(r"^[a-z_][a-z0-9_]*$")


def grant_if_role_exists(privilege_sql: str, role: str) -> str:
    """Return a DO block that grants ``privilege_sql`` to ``role`` only if the role exists.

    ``privilege_sql`` is the part between GRANT and TO, for example
    ``"SELECT ON roles, permissions"``. It must come from migration code, never from user input.
    """
    if not _ROLE.match(role):
        raise ValueError(f"invalid role name: {role!r}")
    statement = f"GRANT {privilege_sql} TO {role}".replace("'", "''")
    return (
        "DO $$ BEGIN "
        f"IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '{role}') THEN "
        f"EXECUTE '{statement}'; "
        "END IF; END $$"
    )
