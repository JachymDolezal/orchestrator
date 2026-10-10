from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import get_agent, get_store, require_auth, is_admin
from core.mcp import client as mcp_client
from models.agents import AgentRecord

router = APIRouter(prefix="/agents", tags=["agents"])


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


def _agent_response(agent: AgentRecord) -> dict:
    return {
        "agent_id": agent.id,
        "name": agent.name,
        "system_prompt": agent.system_prompt,
        "mcp_servers": agent.mcp_servers,
        "model": agent.model,
        "metadata": agent.metadata,
        "allowed_roles": agent.allowed_roles,
        "created_at": agent.created_at,
        "updated_at": agent.updated_at,
    }


@router.post("", status_code=201)
async def create_agent(body: AgentRequest, store=Depends(get_store), auth=Depends(require_auth)):

    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Only admin endpoint")

    agent = await store.create_agent(
        name=body.name,
        system_prompt=body.system_prompt,
        mcp_servers=body.mcp_servers,
        model=body.model,
        metadata=body.metadata,
        allowed_roles=body.allowed_roles,
    )
    return _agent_response(agent)


@router.get("")
async def list_agents(store=Depends(get_store), _=Depends(require_auth)):
    agents = await store.list_agents()
    return [_agent_response(a) for a in agents]


@router.get("/{agent_id}")
async def get_agent_route(_=Depends(require_auth), agent: AgentRecord = Depends(get_agent)):
    return _agent_response(agent)


@router.put("/{agent_id}")
async def update_agent(body: AgentUpdateRequest, auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Only admin endpoint")

    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = await store.update_agent(agent.id, **updates)
    return _agent_response(updated)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(auth=Depends(require_auth), agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Only admin endpoint")

    await store.delete_agent(agent.id)


@router.post("/tools/reload")
async def reload_tools(body: ReloadRequest = ReloadRequest(), auth=Depends(require_auth)):
    if not is_admin(auth):
        raise HTTPException(status_code=403, detail="Only admin endpoint")

    mcp_client.invalidate_cache(body.mcp_urls or None)
    return {"status": "cache invalidated", "mcp_urls": body.mcp_urls or "all"}
