"""Role mapping — the one piece of the auth pipeline that's provider-specific.

TokenVerifier (oidc.py) proves a token is genuine and never changes per
provider. RoleMapper only extracts/normalizes roles from claims that are
*already verified* — it makes no trust decisions of its own, so a bug here
can only narrow permissions, never widen them (see get_role_mapper below).
"""

import logging
from typing import Protocol

from config import Settings, get_settings

log = logging.getLogger(__name__)

# Canonical "admin" role — defined once here (core layer, no framework
# dependency) so api/deps.py, core/mcp/client.py, and core/engine/tools.py
# all check the same thing instead of each keeping their own copy.
ADMIN_ROLE = "admin"
# May create and change agents (their prompt, servers and who may start them),
# nothing else: not tool policies, risks or approvers (R8). Meant for an
# automated author such as a platform's coding agent, so it can build agents
# without holding the admin role.
AGENT_AUTHOR_ROLE = "agent-author"
# May set which MCP servers an agent uses, nothing else. Neither an agent
# author nor this role alone can both write an agent and pick its servers: an
# agent's servers decide which tools (and which data) it can reach, so a
# platform hands this role to the component that checks a server belongs with
# the agent before attaching it (in Bailey, the daemon: one business process
# per agent). Admins may do it too.
CONNECTOR_ADMIN_ROLE = "connector-admin"


def is_admin_role(roles: list[str]) -> bool:
    return ADMIN_ROLE in roles


def can_author_agents(roles: list[str]) -> bool:
    return ADMIN_ROLE in roles or AGENT_AUTHOR_ROLE in roles


def can_set_connectors(roles: list[str]) -> bool:
    return ADMIN_ROLE in roles or CONNECTOR_ADMIN_ROLE in roles


def can_manage_agents(roles: list[str]) -> bool:
    """Sees every agent: those who write agents or set their servers."""
    return can_author_agents(roles) or can_set_connectors(roles)


def can_use_agent(allowed_roles: list[str], roles: list[str]) -> bool:
    """May start a session with an agent: admins, holders of one of its roles,
    and anyone signed in when its roles include "*". An agent that names no
    roles is for admins only, like a tool without a policy (R2)."""
    return ADMIN_ROLE in roles or "*" in allowed_roles or bool(set(allowed_roles) & set(roles))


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


class GroupsClaimRoleMapper:
    """Reads the standard `groups` claim, which many identity providers put in
    their tokens (Bailey, Okta, Authentik, Keycloak with a group mapper). Each
    group is a role as-is, so tool policies and approvers name groups
    ("finance", "finance-approvers").

    Admin comes only from ADMIN_GROUP. The orchestrator's own role names are
    never taken from a group: a group someone happens to name "admin",
    "agent-author" or "connector-admin" must not grant what those roles grant
    here.
    """

    _RESERVED = {ADMIN_ROLE, AGENT_AUTHOR_ROLE, CONNECTOR_ADMIN_ROLE}

    def __init__(self):
        self.settings = get_settings()


    async def get_roles(self, claims: dict, access_token: str) -> list[str]:
        groups = claims.get("groups")
        if not isinstance(groups, list):
            return []
        names = [g for g in groups if isinstance(g, str) and g]
        roles = [g for g in names if g not in self._RESERVED]
        admin_group = self.settings.ADMIN_GROUP
        if admin_group and admin_group in names:
            roles.append(ADMIN_ROLE)
        return roles


_MAPPERS: dict[str, type[RoleMapper]] = {
    "keycloak": KeycloakRoleMapper,
    "groups": GroupsClaimRoleMapper,
}


def _build_role_mapper() -> RoleMapper:
    settings = get_settings()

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
