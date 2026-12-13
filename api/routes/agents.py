import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import AuthContext, get_agent, get_store, require_auth
from core.auth.roles import can_author_agents, can_manage_agents, can_set_connectors, can_use_agent
from core.mcp.client import mcp_client
from models.agents import AgentRecord

audit = logging.getLogger("audit.agents")

router = APIRouter(prefix="/agents", tags=["agents"])


def _require_author(auth: AuthContext) -> None:
    if not can_author_agents(auth.roles):
        raise HTTPException(status_code=403, detail="Admin or agent-author role required.")


def _require_connector_admin(auth: AuthContext) -> None:
    """An agent's MCP servers decide which tools, and so which data and
    actions, it can reach. Agent authors write agents but never pick their
    servers; that is for admins and the connector-admin role."""
    if not can_set_connectors(auth.roles):
        raise HTTPException(
            status_code=403,
            detail="Only an admin or the connector-admin role may set an agent's MCP servers.",
        )


class AgentRequest(BaseModel):
    name: str
    system_prompt: str = ""
    mcp_servers: list[str] = []
    model: Optional[str] = None
    metadata: dict = {}
    allowed_roles: list[str] = []  # "*" = anyone signed in; empty = admins only


class AgentUpdateRequest(BaseModel):
    name: Optional[str] = None
    system_prompt: Optional[str] = None
    mcp_servers: Optional[list[str]] = None
    model: Optional[str] = None
    metadata: Optional[dict] = None
    allowed_roles: Optional[list[str]] = None


class ReloadRequest(BaseModel):
    mcp_urls: list[str] = []


def _agent_response(agent: AgentRecord, auth: AuthContext) -> dict:
    """The system prompt is shown only to those who may change it: it can hold
    business logic or instructions a user should not read or work around."""
    response = {
        "agent_id": agent.id,
        "name": agent.name,
        "mcp_servers": agent.mcp_servers,
        "model": agent.model,
        "metadata": agent.metadata,
        "allowed_roles": agent.allowed_roles,
        "created_at": agent.created_at,
        "updated_at": agent.updated_at,
    }
    if can_author_agents(auth.roles):
        response["system_prompt"] = agent.system_prompt
    return response


@router.post("", status_code=201)
async def create_agent(body: AgentRequest, store=Depends(get_store), auth=Depends(require_auth)):
    _require_author(auth)
    if body.mcp_servers:
        _require_connector_admin(auth)

    agent = await store.agents.create(
        name=body.name,
        system_prompt=body.system_prompt,
        mcp_servers=body.mcp_servers,
        model=body.model,
        metadata=body.metadata,
        allowed_roles=body.allowed_roles,
    )
    audit.info("agent created id=%s name=%r by=%s mcp_servers=%s allowed_roles=%s",
               agent.id, agent.name, auth.user_id, agent.mcp_servers, agent.allowed_roles)
    return _agent_response(agent, auth)


def _visible(agent: AgentRecord, auth: AuthContext) -> bool:
    """A caller sees the agents they may start a session with; those who
    manage agents see all. Another team's agents, their names, servers and
    roles, are none of a user's business, and a list a page shows the user
    holds only agents that will not refuse them."""
    return can_manage_agents(auth.roles) or can_use_agent(agent.allowed_roles, auth.roles)


@router.get("")
async def list_agents(store=Depends(get_store), auth=Depends(require_auth)):
    agents = await store.agents.list()
    return [_agent_response(a, auth) for a in agents if _visible(a, auth)]


@router.get("/{agent_id}")
async def get_agent_route(auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent)):
    # 404, not 403: an agent the caller may not see does not exist for them.
    if not _visible(agent, auth):
        raise HTTPException(status_code=404, detail="Agent not found.")
    return _agent_response(agent, auth)


@router.put("/{agent_id}")
async def update_agent(body: AgentUpdateRequest, auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    # The servers and the rest are separate rights: connector-admin may change
    # only the servers, an agent author everything but the servers.
    if "mcp_servers" in updates:
        _require_connector_admin(auth)
    if set(updates) - {"mcp_servers"} or not updates:
        _require_author(auth)

    updated = await store.agents.update(agent.id, **updates)
    audit.info("agent updated id=%s by=%s fields=%s", agent.id, auth.user_id, sorted(updates))
    if "mcp_servers" in updates:
        audit.info("agent servers set id=%s by=%s mcp_servers=%s", agent.id, auth.user_id, updated.mcp_servers)
    return _agent_response(updated, auth)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    # Open to agent authors, so the platform that deploys agents can also
    # remove them. It grants nothing, and an author could already silence an
    # agent through its prompt. Sessions held with it stay, with their
    # messages and approval requests, as the audit trail (agent_id → NULL).
    _require_author(auth)

    await store.agents.delete(agent.id)
    audit.info("agent deleted id=%s by=%s", agent.id, auth.user_id)


@router.post("/tools/reload")
async def reload_tools(body: ReloadRequest = ReloadRequest(), auth=Depends(require_auth)):
    # Open to agent authors: it only drops cached tool lists, so a server's
    # changed tools are listed again. It grants nothing; policies still decide.
    _require_author(auth)

    mcp_client.invalidate_cache(body.mcp_urls or None)
    return {"status": "cache invalidated", "mcp_urls": body.mcp_urls or "all"}
