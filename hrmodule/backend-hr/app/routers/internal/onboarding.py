"""Onboarding endpoints — template management, candidate CRUD, create employee from candidate, forms list & PDF."""

import io
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.employee import Employee
from app.models.onboarding import OnboardingTemplate, OnboardingCandidate
from app.routers.internal import router


# ── Schemas ──

class TemplateOut(BaseModel):
    id: str
    name: str
    sections: list
    is_active: bool
    model_config = {"from_attributes": True}


class CandidateOut(BaseModel):
    id: str
    template_id: str
    name: str
    email: str
    token: str
    status: str
    expires_at: datetime
    answers: dict | None = None
    employee_id: str | None = None
    created_at: datetime
    submitted_at: datetime | None = None
    internal_data: dict | None = None
    model_config = {"from_attributes": True}


# ── Template endpoints ──

@router.get("/hr/onboarding/template")
async def get_active_template(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(OnboardingTemplate).where(OnboardingTemplate.is_active == True).limit(1)
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="No active template")
    return TemplateOut.model_validate(template)


@router.put("/hr/onboarding/template/{template_id}")
async def update_template(template_id: str, data: dict, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(OnboardingTemplate).where(OnboardingTemplate.id == template_id)
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    if "sections" in data:
        template.sections = data["sections"]
    if "name" in data:
        template.name = data["name"]

    await db.commit()
    return TemplateOut.model_validate(template)


# ── Candidate endpoints ──

@router.get("/hr/onboarding/candidates", response_model=list[CandidateOut])
async def list_candidates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(OnboardingCandidate).order_by(OnboardingCandidate.created_at.desc())
    )
    candidates = result.scalars().all()

    # Auto-expire
    now = datetime.now().astimezone()
    for c in candidates:
        if c.status in ("invited", "in_progress") and c.expires_at and c.expires_at < now:
            c.status = "expired"
    await db.commit()

    return [CandidateOut.model_validate(c) for c in candidates]


class InviteRequest(BaseModel):
    name: str
    email: str
    expires_days: int = 7
    # Internal HR data for contract preparation
    start_date: str | None = None
    end_date: str | None = None
    hourly_rate: float | None = None
    monthly_rate: float | None = None
    rate_currency: str = "CZK"
    position: str | None = None
    supervisor: str | None = None


@router.post("/hr/onboarding/candidates/invite")
async def invite_candidate(data: InviteRequest, db: AsyncSession = Depends(get_db)):
    # Get active template
    result = await db.execute(
        select(OnboardingTemplate).where(OnboardingTemplate.is_active == True).limit(1)
    )
    template = result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=400, detail="No active template configured")

    expires_at = datetime.now().astimezone() + timedelta(days=data.expires_days)

    internal_data = {}
    for field in ("start_date", "end_date", "hourly_rate", "monthly_rate", "rate_currency", "position", "supervisor"):
        val = getattr(data, field, None)
        if val is not None:
            internal_data[field] = val

    candidate = OnboardingCandidate(
        template_id=template.id,
        name=data.name,
        email=data.email,
        expires_at=expires_at,
        internal_data=internal_data or None,
    )
    db.add(candidate)
    await db.commit()
    await db.refresh(candidate)

    return CandidateOut.model_validate(candidate)


@router.get("/hr/onboarding/candidates/{candidate_id}")
async def get_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(OnboardingCandidate).where(OnboardingCandidate.id == candidate_id)
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")
    return CandidateOut.model_validate(candidate)


@router.delete("/hr/onboarding/candidates/{candidate_id}")
async def delete_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(OnboardingCandidate).where(OnboardingCandidate.id == candidate_id)
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")
    await db.delete(candidate)
    await db.commit()
    return {"deleted": True}


@router.post("/hr/onboarding/candidates/{candidate_id}/create-employee")
async def create_employee_from_candidate(candidate_id: str, db: AsyncSession = Depends(get_db)):
    """Create an Employee record from a submitted onboarding candidate."""
    result = await db.execute(
        select(OnboardingCandidate).where(OnboardingCandidate.id == candidate_id)
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")
    if candidate.status != "submitted":
        raise HTTPException(status_code=400, detail=f"Candidate status is '{candidate.status}', expected 'submitted'")
    if candidate.employee_id:
        raise HTTPException(status_code=400, detail="Employee already created")

    answers = candidate.answers or {}

    from datetime import date as date_cls

    def _parse_date(val):
        if not val:
            return None
        if isinstance(val, str):
            try:
                return date_cls.fromisoformat(val)
            except ValueError:
                return None
        return val

    # Map answers to Employee fields
    emp = Employee(
        first_name=answers.get("first_name", candidate.name.split()[0] if candidate.name else ""),
        last_name=answers.get("last_name", candidate.name.split()[-1] if candidate.name else ""),
        title=answers.get("title") or None,
        birth_date=_parse_date(answers.get("birth_date")),
        birth_number=answers.get("birth_number") or None,
        birth_place=answers.get("birth_place") or None,
        email_personal=answers.get("email_personal") or candidate.email,
        phone_personal=answers.get("phone_personal") or None,
        addr_street=answers.get("addr_street") or None,
        addr_city=answers.get("addr_city") or None,
        addr_zip=answers.get("addr_zip") or None,
        work_addr_street=answers.get("work_addr_street") or None,
        work_addr_city=answers.get("work_addr_city") or None,
        work_addr_zip=answers.get("work_addr_zip") or None,
        department=answers.get("department") or None,
        position=answers.get("position") or None,
        hire_date=_parse_date(answers.get("hire_date")),
        bank_account=answers.get("bank_account") or None,
        ico=answers.get("ico") or None,
        epc=answers.get("epc") or None,
        iban=answers.get("iban") or None,
        swift=answers.get("swift") or None,
        discord_name=answers.get("discord_name") or None,
        employment_type=answers.get("employment_type") or None,
        work_location=answers.get("work_location") or None,
        emergency_contact_name=answers.get("emergency_contact_name") or None,
        emergency_contact_phone=answers.get("emergency_contact_phone") or None,
        status="Probation",
    )

    db.add(emp)
    await db.flush()

    candidate.employee_id = emp.employee_id
    candidate.status = "approved"
    await db.commit()

    return {"employee_id": emp.employee_id, "status": "approved"}


# ── Employee forms ──

class FormOut(BaseModel):
    candidate_id: str
    template_name: str
    status: str
    submitted_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/hr/employees/{employee_id}/forms", response_model=list[FormOut])
async def list_employee_forms(employee_id: str, db: AsyncSession = Depends(get_db)):
    """List all forms (onboarding submissions) linked to an employee."""
    result = await db.execute(
        select(OnboardingCandidate, OnboardingTemplate.name)
        .join(OnboardingTemplate, OnboardingCandidate.template_id == OnboardingTemplate.id)
        .where(OnboardingCandidate.employee_id == employee_id)
        .order_by(OnboardingCandidate.created_at.desc())
    )
    rows = result.all()
    return [
        FormOut(
            candidate_id=cand.id,
            template_name=tmpl_name,
            status=cand.status,
            submitted_at=cand.submitted_at,
            created_at=cand.created_at,
        )
        for cand, tmpl_name in rows
    ]


@router.get("/hr/employees/{employee_id}/forms/{candidate_id}/pdf")
async def get_form_pdf(employee_id: str, candidate_id: str, db: AsyncSession = Depends(get_db)):
    """Generate a PDF of a submitted onboarding form."""
    result = await db.execute(
        select(OnboardingCandidate).where(
            OnboardingCandidate.id == candidate_id,
            OnboardingCandidate.employee_id == employee_id,
        )
    )
    candidate = result.scalar_one_or_none()
    if not candidate:
        raise HTTPException(status_code=404, detail="Form not found")

    tmpl_result = await db.execute(
        select(OnboardingTemplate).where(OnboardingTemplate.id == candidate.template_id)
    )
    template = tmpl_result.scalar_one_or_none()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    pdf_bytes = _render_form_pdf(candidate, template)

    # Sanitize filename for HTTP header (ASCII only)
    safe_name = candidate.name.encode("ascii", errors="replace").decode("ascii").replace("?", "_")
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="form-{safe_name}.pdf"',
        },
    )


def _render_form_pdf(candidate: OnboardingCandidate, template: OnboardingTemplate) -> bytes:
    """Render onboarding answers as a PDF document with full Czech/Unicode support."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)

    # Register DejaVu Sans for full Unicode (Czech diacritics)
    font_dir = "/usr/share/fonts/truetype/dejavu"
    pdf.add_font("DejaVu", "", f"{font_dir}/DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", f"{font_dir}/DejaVuSans-Bold.ttf")

    pdf.add_page()

    # Title
    pdf.set_font("DejaVu", "B", 18)
    pdf.cell(0, 12, template.name, new_x="LMARGIN", new_y="NEXT")

    # Candidate info
    pdf.set_font("DejaVu", "", 10)
    pdf.set_text_color(100, 100, 100)
    submitted = candidate.submitted_at.strftime("%d.%m.%Y %H:%M") if candidate.submitted_at else "—"
    pdf.cell(0, 6, f"{candidate.name}  |  {candidate.email}  |  Odesláno: {submitted}  |  Status: {candidate.status}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(4)

    answers = candidate.answers or {}

    for section in template.sections:
        if not section.get("enabled", True):
            continue

        fields = [f for f in section.get("fields", []) if f.get("enabled", True)]
        if not fields:
            continue

        # Section header
        pdf.set_fill_color(245, 130, 31)  # BitSwan orange
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("DejaVu", "B", 11)
        pdf.cell(0, 8, f"  {section.get('title', '')}", fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.ln(2)

        # Fields
        for field in fields:
            key = field.get("key", "")
            label = field.get("label", key)
            raw_value = answers.get(key, "")
            field_type = field.get("type", "text")

            # Format value
            if field_type == "checkbox":
                value = "Ano" if raw_value == "true" else "Ne" if raw_value else "—"
            elif field_type == "select" and raw_value:
                options = field.get("options", [])
                matched = [o["label"] for o in options if o.get("value") == raw_value]
                value = matched[0] if matched else raw_value
            else:
                value = str(raw_value) if raw_value else "—"

            # Label
            pdf.set_font("DejaVu", "B", 9)
            pdf.set_text_color(80, 80, 80)
            pdf.cell(70, 6, label, new_x="END")

            # Value
            pdf.set_font("DejaVu", "", 9)
            pdf.set_text_color(0, 0, 0)

            if field_type == "textarea" and value != "—" and len(value) > 60:
                pdf.ln()
                pdf.set_x(80)
                pdf.multi_cell(0, 5, value)
            else:
                pdf.cell(0, 6, value, new_x="LMARGIN", new_y="NEXT")

        pdf.ln(3)

    return pdf.output()
