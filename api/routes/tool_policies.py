"""
Tool policy — orchestrator-owned config, set by an administrator: who may call
each tool (allowed_roles, "*" = any signed-in user), who approves its high-risk
calls (approver_role) and optionally a stricter risk tier. MCP servers only
declare a risk (core/mcp/client.py); the tier used is the stricter of the two
(models/tool_policy.py::effective_risk). Kept here so it's changeable without a
code deploy and auditable in one place across every MCP server.

A policy belongs to a tool on one MCP server: every single-policy route takes
?server=<the server URL, as GET /tools lists it>. Two servers offering a tool of
the same name (two connectors, two stages of one connector) each need their own
policy; one never inherits another's.

No row for a (server, tool) means default-deny — see docs/security-requirements.md §3.6.
Admin-only: these endpoints control who can do what everywhere else in the
system, so they're gated on the same admin role as everything else in §3.4
(not a separate "platform-admin" tier yet — see the note in the PR/summary).
"""

import logging
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.deps import AuthContext, get_store, is_admin, require_auth
from core.mcp.client import mcp_client
from models.tool_policy import ToolPolicyRecord, effective_risk

log = logging.getLogger("audit.tool_policy")

router = APIRouter(prefix="/tool-policies", tags=["tool-policies"])
# The tools themselves, for whoever sets their policies.
tools_router = APIRouter(prefix="/tools", tags=["tool-policies"])


MAX_APPROVAL_TIMEOUT = 90 * 24 * 3600


class SetToolPolicyRequest(BaseModel):
    allowed_roles: list[str]
    approver_role: str = ""
    # "" = keep the tool server's declared tier. A value can only raise it.
    risk: Literal["", "low", "medium", "high"] = ""
    # Seconds a high-risk call waits for its approver. None = the server
    # default (APPROVAL_TIMEOUT_SECONDS), 0 = it never expires; the requester
    # can always withdraw it. At most 90 days.
    approval_timeout: Optional[int] = Field(default=None, ge=0, le=MAX_APPROVAL_TIMEOUT)


# The server whose tool a route is about, exactly as GET /tools lists it.
ServerParam = Query(..., min_length=1, max_length=2048,
                    description="The MCP server URL the tool is served from, as GET /tools lists it.")


def _require_admin(auth: AuthContext) -> None:
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Admin role required.")


def _response(record: ToolPolicyRecord) -> dict:
    return {
        "tool_name": record.tool_name,
        "server": record.server,
        "allowed_roles": record.allowed_roles,
        "approver_role": record.approver_role,
        "risk": record.risk,
        "approval_timeout": record.approval_timeout,
        "updated_at": record.updated_at,
        "updated_by": record.updated_by,
    }


def _audited(record: ToolPolicyRecord) -> dict:
    return {"allowed_roles": record.allowed_roles, "approver_role": record.approver_role,
            "risk": record.risk, "approval_timeout": record.approval_timeout}


@router.get("")
async def list_tool_policies(store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    _require_admin(auth)
    records = await store.list_tool_role_policies()
    return [_response(r) for r in records]


@router.get("/{tool_name}")
async def get_tool_policy(
    tool_name: str,
    server: str = ServerParam,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    _require_admin(auth)
    record = await store.get_tool_role_policy(server, tool_name)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail="No policy configured for this tool — default-deny applies if it's restricted.",
        )
    return _response(record)


@router.put("/{tool_name}")
async def set_tool_policy(
    tool_name: str,
    body: SetToolPolicyRequest,
    server: str = ServerParam,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    _require_admin(auth)

    # Fail-closed rule from §3.6: a high-risk tool can never end up allowed
    # without an approver — reject the write here rather than letting it
    # silently become an uncallable/unescalatable tool later.
    declared = await mcp_client.resolve_tool_policy(server, tool_name, store)

    if declared is None:
        raise HTTPException(
            status_code=404,
            detail="No server an agent uses offers this tool at that address.",
        )

    requested = ToolPolicyRecord(tool_name=tool_name, server=server, risk=body.risk)
    if effective_risk(declared.get("risk"), requested) == "high" and not body.approver_role:
        raise HTTPException(
            status_code=400,
            detail="This tool is high-risk — approver_role is required.",
        )

    before = await store.get_tool_role_policy(server, tool_name)
    after = await store.set_tool_role_policy(
        server=server,
        tool_name=tool_name,
        allowed_roles=body.allowed_roles,
        approver_role=body.approver_role,
        risk=body.risk,
        approval_timeout=body.approval_timeout,
        updated_by=auth.user_id,
    )
    log.info(
        "tool_role_policy changed tool=%s server=%s by=%s before=%s after=%s",
        tool_name,
        server,
        auth.user_id,
        _audited(before) if before else None,
        _audited(after),
    )
    return _response(after)


@router.delete("/{tool_name}", status_code=204)
async def delete_tool_policy(
    tool_name: str,
    server: str = ServerParam,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    _require_admin(auth)
    before = await store.get_tool_role_policy(server, tool_name)
    await store.delete_tool_role_policy(server, tool_name)
    log.info(
        "tool_role_policy deleted tool=%s server=%s by=%s before=%s (now default-deny)",
        tool_name,
        server,
        auth.user_id,
        {"allowed_roles": before.allowed_roles, "approver_role": before.approver_role} if before else None,
    )


@tools_router.get("")
async def list_tools(store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    """Every tool the registered agents' servers offer, with what its server
    declares, the administrator's policy (None = nobody but admins may use
    it) and the risk tier that applies. Admin-only: it is the input to
    setting policies, and lists tools a user may not even see."""
    _require_admin(auth)
    await mcp_client.refresh_known_servers(store)
    records = await store.list_tool_role_policies()
    policies = {(p.server, p.tool_name): p for p in records}
    # Policies set before they were per server: shown with the tool so an
    # admin can set them again, never applied.
    earlier = {p.tool_name: p for p in records if not p.server}
    out = []
    for name, server, declared in mcp_client.known_tools():
        record = policies.get((server, name))
        previous = earlier.get(name) if record is None else None
        out.append({
            "tool": name,
            "server": server,
            "declared_risk": declared.get("risk", "medium"),
            "risk": effective_risk(declared.get("risk"), record),
            "policy": _response(record) if record is not None else None,
            "previous_policy": _response(previous) if previous is not None else None,
        })
    return out
