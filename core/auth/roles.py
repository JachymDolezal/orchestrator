"""Role mapping — the one piece of the auth pipeline that's provider-specific.

TokenVerifier (oidc.py) proves a token is genuine and never changes per
provider. RoleMapper only extracts/normalizes roles from claims that are
*already verified* — it makes no trust decisions of its own, so a bug here
can only narrow permissions, never widen them (see get_role_mapper below).
"""

import logging
from typing import Protocol

from config import Settings

log = logging.getLogger(__name__)
settings = Settings()

# Canonical "admin" role — defined once here (core layer, no framework
# dependency) so api/deps.py, core/mcp/client.py, and core/engine/tools.py
# all check the same thing instead of each keeping their own copy.
ADMIN_ROLE = "admin"
# May create and change agents (their prompt, servers and who may start them),
# nothing else: not tool policies, risks or approvers (R8). Meant for Bailey's
# coding agent, so it can build agents without holding the admin role.
AGENT_AUTHOR_ROLE = "agent-author"


def is_admin_role(roles: list[str]) -> bool:
    return ADMIN_ROLE in roles


def can_author_agents(roles: list[str]) -> bool:
    return ADMIN_ROLE in roles or AGENT_AUTHOR_ROLE in roles


class RoleMapper(Protocol):
    async def get_roles(self, claims: dict, access_token: str) -> list[str]: ...


class KeycloakRoleMapper:
    """Reads Keycloak's realm_access.roles claim. Composite roles are already
    flattened into this list by Keycloak before the token is issued."""

    async def get_roles(self, claims: dict, access_token: str) -> list[str]:
        realm_access = claims.get("realm_access")
        if not isinstance(realm_access, dict):
            return []
        roles = realm_access.get("roles")
        if not isinstance(roles, list):
            return []
        return [r for r in roles if isinstance(r, str)]


_MAPPERS: dict[str, type[RoleMapper]] = {
    "keycloak": KeycloakRoleMapper,
}


def _build_role_mapper() -> RoleMapper:
    mapper_cls = _MAPPERS.get(settings.AUTH_PROVIDER)
    if mapper_cls is None:
        raise RuntimeError(
            f"Unknown AUTH_PROVIDER={settings.AUTH_PROVIDER!r}. "
            f"Available: {sorted(_MAPPERS)}"
        )
    return mapper_cls()


# Built once at import time (not lazily on first request) so a bad
# AUTH_PROVIDER value fails at startup, same as the OIDC config checks in
# main.py — never silently falls back to "no roles required" behavior.
_role_mapper: RoleMapper = _build_role_mapper()


async def get_roles(claims: dict, access_token: str) -> list[str]:
    try:
        roles = await _role_mapper.get_roles(claims, access_token)
    except Exception:
        log.exception("RoleMapper failed — treating as no roles")
        return []
    return roles or []
