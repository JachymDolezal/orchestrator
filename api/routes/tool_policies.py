"""
Tool policy — orchestrator-owned config, set by an administrator: who may call
each tool (allowed_roles, "*" = any signed-in user), who approves its high-risk
calls (approver_role) and optionally a stricter risk tier. MCP servers only
declare a risk (core/mcp/client.py); the tier used is the stricter of the two
(models/tool_policy.py::effective_risk). Kept here so it's changeable without a
code deploy and auditable in one place across every MCP server.

No row for a tool means default-deny — see docs/security-requirements.md §3.6.
Admin-only: these endpoints control who can do what everywhere else in the
system, so they're gated on the same admin role as everything else in §3.4
(not a separate "platform-admin" tier yet — see the note in the PR/summary).
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import AuthContext, get_store, is_admin, require_auth
from core.mcp.client import mcp_client
from models.tool_policy import ToolPolicyRecord, effective_risk

log = logging.getLogger("audit.tool_policy")

router = APIRouter(prefix="/tool-policies", tags=["tool-policies"])


class SetToolPolicyRequest(BaseModel):
    allowed_roles: list[str]
    approver_role: str = ""
    # "" = keep the tool server's declared tier. A value can only raise it.
    risk: Literal["", "low", "medium", "high"] = ""


def _require_admin(auth: AuthContext) -> None:
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Admin role required.")


def _response(record: ToolPolicyRecord) -> dict:
    return {
        "tool_name": record.tool_name,
        "allowed_roles": record.allowed_roles,
        "approver_role": record.approver_role,
        "risk": record.risk,
        "updated_at": record.updated_at,
        "updated_by": record.updated_by,
    }


@router.get("")
async def list_tool_policies(store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    _require_admin(auth)
    records = await store.list_tool_role_policies()
    return [_response(r) for r in records]


@router.get("/{tool_name}")
async def get_tool_policy(tool_name: str, store=Depends(get_store), auth: AuthContext = Depends(require_auth)):
    _require_admin(auth)
    record = await store.get_tool_role_policy(tool_name)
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
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    _require_admin(auth)

    # Fail-closed rule from §3.6: a high-risk tool can never end up allowed
    # without an approver — reject the write here rather than letting it
    # silently become an uncallable/unescalatable tool later.
    declared = await mcp_client.resolve_tool_policy(tool_name, store)

    if declared is None:
        raise HTTPException(
            status_code=404,
            detail="The tool is not found"
        )

    requested = ToolPolicyRecord(tool_name=tool_name, risk=body.risk)
    if effective_risk(declared.get("risk"), requested) == "high" and not body.approver_role:
        raise HTTPException(
            status_code=400,
            detail="This tool is high-risk — approver_role is required.",
        )

    before = await store.get_tool_role_policy(tool_name)
    after = await store.set_tool_role_policy(
        tool_name=tool_name,
        allowed_roles=body.allowed_roles,
        approver_role=body.approver_role,
        risk=body.risk,
        updated_by=auth.user_id,
    )
    log.info(
        "tool_role_policy changed tool=%s by=%s before=%s after=%s",
        tool_name,
        auth.user_id,
        {"allowed_roles": before.allowed_roles, "approver_role": before.approver_role, "risk": before.risk} if before else None,
        {"allowed_roles": after.allowed_roles, "approver_role": after.approver_role, "risk": after.risk},
    )
    return _response(after)


@router.delete("/{tool_name}", status_code=204)
async def delete_tool_policy(
    tool_name: str,
    store=Depends(get_store),
    auth: AuthContext = Depends(require_auth),
):
    _require_admin(auth)
    before = await store.get_tool_role_policy(tool_name)
    await store.delete_tool_role_policy(tool_name)
    log.info(
        "tool_role_policy deleted tool=%s by=%s before=%s (now default-deny)",
        tool_name,
        auth.user_id,
        {"allowed_roles": before.allowed_roles, "approver_role": before.approver_role} if before else None,
    )
