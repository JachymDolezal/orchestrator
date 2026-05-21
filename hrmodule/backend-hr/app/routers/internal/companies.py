"""Company CRUD — employer entities used in contracts and document templates."""

from datetime import datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.company import Company
from app.routers.internal import router


class CompanyCreate(BaseModel):
    name: str
    short_code: str | None = None
    full_name: str
    ico: str | None = None
    address: str | None = None
    contact_person: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    is_active: bool = True


class CompanyOut(BaseModel):
    id: str
    name: str
    short_code: str | None = None
    full_name: str
    ico: str | None = None
    address: str | None = None
    contact_person: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    is_active: bool
    created_at: datetime
    model_config = {"from_attributes": True}


@router.get("/hr/companies", response_model=list[CompanyOut])
async def list_companies(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Company).order_by(Company.name))
    return [CompanyOut.model_validate(c) for c in result.scalars().all()]


@router.post("/hr/companies", response_model=CompanyOut)
async def create_company(data: CompanyCreate, db: AsyncSession = Depends(get_db)):
    c = Company(
        name=data.name,
        short_code=data.short_code,
        full_name=data.full_name,
        ico=data.ico,
        address=data.address,
        contact_person=data.contact_person,
        contact_email=data.contact_email,
        contact_phone=data.contact_phone,
        is_active=data.is_active,
    )
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return CompanyOut.model_validate(c)


@router.put("/hr/companies/{company_id}", response_model=CompanyOut)
async def update_company(company_id: str, data: CompanyCreate, db: AsyncSession = Depends(get_db)):
    c = (await db.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Company not found")
    c.name = data.name
    c.short_code = data.short_code
    c.full_name = data.full_name
    c.ico = data.ico
    c.address = data.address
    c.contact_person = data.contact_person
    c.contact_email = data.contact_email
    c.contact_phone = data.contact_phone
    c.is_active = data.is_active
    await db.commit()
    await db.refresh(c)
    return CompanyOut.model_validate(c)


@router.get("/hr/companies/mappings")
async def get_company_mappings(db: AsyncSession = Depends(get_db)):
    """Return name↔short_code mappings for use across the app."""
    result = await db.execute(select(Company).where(Company.is_active == True))
    companies = result.scalars().all()
    name_to_code = {}
    code_to_name = {}
    for c in companies:
        if c.short_code:
            name_to_code[c.name] = c.short_code
            code_to_name[c.short_code] = c.name
    return {"name_to_code": name_to_code, "code_to_name": code_to_name}


@router.delete("/hr/companies/{company_id}")
async def delete_company(company_id: str, db: AsyncSession = Depends(get_db)):
    c = (await db.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="Company not found")
    await db.delete(c)
    await db.commit()
    return {"deleted": True}
