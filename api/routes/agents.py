from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import get_agent, get_store, require_auth
from core.mcp import client as mcp_client
from models.agents import AgentRecord

router = APIRouter(prefix="/agents", tags=["agents"])


class AgentRequest(BaseModel):
    name: str
    system_prompt: str = ""
    mcp_servers: list[str] = []
    model: Optional[str] = None
    metadata: dict = {}


class AgentUpdateRequest(BaseModel):
    name: Optional[str] = None
    system_prompt: Optional[str] = None
    mcp_servers: Optional[list[str]] = None
    model: Optional[str] = None
    metadata: Optional[dict] = None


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
        "created_at": agent.created_at,
        "updated_at": agent.updated_at,
    }


@router.post("", status_code=201, dependencies=[Depends(require_auth)])
async def create_agent(body: AgentRequest, store=Depends(get_store)):
    agent = await store.create_agent(
        name=body.name,
        system_prompt=body.system_prompt,
        mcp_servers=body.mcp_servers,
        model=body.model,
        metadata=body.metadata,
    )
    return _agent_response(agent)


@router.get("", dependencies=[Depends(require_auth)])
async def list_agents(store=Depends(get_store)):
    agents = await store.list_agents()
    return [_agent_response(a) for a in agents]


@router.get("/{agent_id}", dependencies=[Depends(require_auth)])
async def get_agent_route(agent: AgentRecord = Depends(get_agent)):
    return _agent_response(agent)


@router.put("/{agent_id}", dependencies=[Depends(require_auth)])
async def update_agent(body: AgentUpdateRequest, agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = await store.update_agent(agent.id, **updates)
    return _agent_response(updated)


@router.delete("/{agent_id}", status_code=204, dependencies=[Depends(require_auth)])
async def delete_agent(agent: AgentRecord = Depends(get_agent), store=Depends(get_store)):
    await store.delete_agent(agent.id)


@router.post("/tools/reload", dependencies=[Depends(require_auth)])
async def reload_tools(body: ReloadRequest = ReloadRequest()):
    mcp_client.invalidate_cache(body.mcp_urls or None)
    return {"status": "cache invalidated", "mcp_urls": body.mcp_urls or "all"}
