"""Workflow CRUD — markdown workflow definitions for AI assistant orchestration."""

from datetime import datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.workflow import Workflow
from app.routers.internal import router


class WorkflowCreate(BaseModel):
    name: str
    body: str = ""
    is_active: bool = True


class WorkflowOut(BaseModel):
    id: str
    name: str
    body: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    model_config = {"from_attributes": True}


@router.get("/hr/workflows", response_model=list[WorkflowOut])
async def list_workflows(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Workflow).order_by(Workflow.name))
    return [WorkflowOut.model_validate(w) for w in result.scalars().all()]


@router.post("/hr/workflows", response_model=WorkflowOut)
async def create_workflow(data: WorkflowCreate, db: AsyncSession = Depends(get_db)):
    w = Workflow(name=data.name, body=data.body, is_active=data.is_active)
    db.add(w)
    await db.commit()
    await db.refresh(w)
    return WorkflowOut.model_validate(w)


@router.put("/hr/workflows/{workflow_id}", response_model=WorkflowOut)
async def update_workflow(workflow_id: str, data: WorkflowCreate, db: AsyncSession = Depends(get_db)):
    w = (await db.execute(select(Workflow).where(Workflow.id == workflow_id))).scalar_one_or_none()
    if not w:
        raise HTTPException(status_code=404, detail="Workflow not found")
    w.name = data.name
    w.body = data.body
    w.is_active = data.is_active
    await db.commit()
    await db.refresh(w)
    return WorkflowOut.model_validate(w)


@router.delete("/hr/workflows/{workflow_id}")
async def delete_workflow(workflow_id: str, db: AsyncSession = Depends(get_db)):
    w = (await db.execute(select(Workflow).where(Workflow.id == workflow_id))).scalar_one_or_none()
    if not w:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await db.delete(w)
    await db.commit()
    return {"deleted": True}


async def get_active_workflows_text(db: AsyncSession) -> str:
    """Return all active workflows as a single text block for the AI system prompt."""
    result = await db.execute(
        select(Workflow).where(Workflow.is_active == True).order_by(Workflow.name)
    )
    workflows = result.scalars().all()
    if not workflows:
        return ""
    parts = []
    for w in workflows:
        parts.append(f"### {w.name}\n\n{w.body}")
    return "## Workflows\n\nFollow these workflow instructions when the user requests these operations. Execute steps in order.\n\n" + "\n\n---\n\n".join(parts)
