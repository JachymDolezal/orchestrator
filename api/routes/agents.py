import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import AuthContext, get_agent, get_store, require_auth, is_admin
from core.auth.roles import can_author_agents
from core.mcp.client import mcp_client
from models.agents import AgentRecord

audit = logging.getLogger("audit.agents")

router = APIRouter(prefix="/agents", tags=["agents"])


def _require_author(auth: AuthContext) -> None:
    if not can_author_agents(auth.roles):
        raise HTTPException(status_code=403, detail="Admin or agent-author role required.")


class AgentRequest(BaseModel):
    name: str
    system_prompt: str = ""
    mcp_servers: list[str] = []
    model: Optional[str] = None
    metadata: dict = {}
    allowed_roles: list[str] = []  # empty = any authenticated user may start a session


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

    agent = await store.create_agent(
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


@router.get("")
async def list_agents(store=Depends(get_store), auth=Depends(require_auth)):
    agents = await store.list_agents()
    return [_agent_response(a, auth) for a in agents]


@router.get("/{agent_id}")
async def get_agent_route(auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent)):
    return _agent_response(agent, auth)


@router.put("/{agent_id}")
async def update_agent(body: AgentUpdateRequest, auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    _require_author(auth)

    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = await store.update_agent(agent.id, **updates)
    audit.info("agent updated id=%s by=%s fields=%s", agent.id, auth.user_id, sorted(updates))
    return _agent_response(updated, auth)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Only admin endpoint")

    await store.delete_agent(agent.id)
    audit.info("agent deleted id=%s by=%s", agent.id, auth.user_id)


@router.post("/tools/reload")
async def reload_tools(body: ReloadRequest = ReloadRequest(), auth=Depends(require_auth)):
    # Open to agent authors: it only drops cached tool lists, so a server's
    # changed tools are listed again. It grants nothing; policies still decide.
    _require_author(auth)

    mcp_client.invalidate_cache(body.mcp_urls or None)
    return {"status": "cache invalidated", "mcp_urls": body.mcp_urls or "all"}
