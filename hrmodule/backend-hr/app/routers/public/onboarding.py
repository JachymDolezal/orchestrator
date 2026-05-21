"""Public onboarding endpoints — no authentication required.
Accessed by candidates via unique token URL."""

from datetime import datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.onboarding import OnboardingTemplate, OnboardingCandidate
from app.routers.public import router


class PublicCandidateOut(BaseModel):
    name: str
    email: str
    status: str
    sections: list  # template sections
    answers: dict | None = None


@router.get("/onboarding/{token}")
async def get_onboarding_form(token: str, db: AsyncSession = Depends(get_db)):
    """Get the onboarding form for a candidate by token."""
    result = await db.execute(
        select(OnboardingCandidate).where(OnboardingCandidate.token == token)
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Invalid or expired link")

    # Check expiry
    now = datetime.now().astimezone()
    if candidate.expires_at and candidate.expires_at < now:
        if candidate.status in ("invited", "in_progress"):
            candidate.status = "expired"
            await db.commit()
        raise HTTPException(status_code=410, detail="This link has expired")

    if candidate.status == "approved":
        raise HTTPException(status_code=410, detail="This onboarding has been completed")

    # Get template
    tmpl = (await db.execute(
        select(OnboardingTemplate).where(OnboardingTemplate.id == candidate.template_id)
    )).scalar_one_or_none()

    if not tmpl:
        raise HTTPException(status_code=500, detail="Template not found")

    # Filter only enabled sections and fields
    sections = []
    for section in tmpl.sections:
        if not section.get("enabled", True):
            continue
        fields = [f for f in section.get("fields", []) if f.get("enabled", True)]
        if fields:
            sections.append({**section, "fields": fields})

    return PublicCandidateOut(
        name=candidate.name,
        email=candidate.email,
        status=candidate.status,
        sections=sections,
        answers=candidate.answers,
    )


class SaveAnswersRequest(BaseModel):
    answers: dict
    submit: bool = False


@router.post("/onboarding/{token}")
async def save_onboarding_answers(token: str, data: SaveAnswersRequest, db: AsyncSession = Depends(get_db)):
    """Save (or submit) onboarding answers."""
    result = await db.execute(
        select(OnboardingCandidate).where(OnboardingCandidate.token == token)
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Invalid or expired link")

    now = datetime.now().astimezone()
    if candidate.expires_at and candidate.expires_at < now:
        raise HTTPException(status_code=410, detail="This link has expired")

    if candidate.status in ("submitted", "approved"):
        raise HTTPException(status_code=400, detail="This onboarding has already been submitted")

    candidate.answers = data.answers

    if data.submit:
        candidate.status = "submitted"
        candidate.submitted_at = now
    elif candidate.status == "invited":
        candidate.status = "in_progress"

    await db.commit()

    return {"status": candidate.status}
