from datetime import date, datetime

from fastapi import Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy import select, delete, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.employee import Employee
from app.models.contract import Contract, Amendment
from app.models.payroll import PayrollRecord, SalaryChange
from app.models.document import EmployeeDocument
from app.models.project_hours import EmployeeProjectHours
from app.models.project_revenue import ProjectRevenue
from app.models.project_mapping import ProjectMapping
from app.models.company import Company
from app.routers.internal import router


async def _get_client_to_employer(db) -> dict[str, str]:
    """Load short_code → name mapping from companies table."""
    result = await db.execute(select(Company).where(Company.is_active == True))
    return {c.short_code: c.name for c in result.scalars().all() if c.short_code}


# ── Pydantic schemas ──

class AddressSchema(BaseModel):
    street: str
    city: str
    zip: str
    country: str = "CZ"


class EmployeeCreate(BaseModel):
    first_name: str
    last_name: str
    maiden_name: str | None = None
    birth_date: date | None = None
    birth_number: str | None = None
    personal_id_type: str | None = None
    personal_id_number: str | None = None
    nationality: str | None = None
    gender: str | None = None
    email_work: str | None = None
    email_personal: str | None = None
    phone_work: str | None = None
    phone_personal: str | None = None
    address_permanent: AddressSchema | None = None
    address_mailing: AddressSchema | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    hire_date: date | None = None
    department: str | None = None
    position: str | None = None
    employment_type: str | None = None
    work_location: str | None = None
    seniority_level: str | None = None
    bank_account: str | None = None
    tax_residence: str | None = None
    tax_discount_children: int | None = None
    tax_discount_spouse: bool | None = None
    health_insurer_code: str | None = None
    health_insurer_valid_from: date | None = None


class EmployeeOut(BaseModel):
    employee_id: str
    first_name: str
    last_name: str
    maiden_name: str | None = None
    birth_date: date | None = None
    birth_number: str | None = None
    personal_id_type: str | None = None
    personal_id_number: str | None = None
    nationality: str | None = None
    gender: str | None = None
    email_work: str | None = None
    email_personal: str | None = None
    phone_work: str | None = None
    phone_personal: str | None = None
    address_permanent: AddressSchema | None = None
    address_mailing: AddressSchema | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    hire_date: date | None = None
    end_date: date | None = None
    status: str
    department: str | None = None
    position: str | None = None
    employment_type: str | None = None
    manager_id: str | None = None
    work_location: str | None = None
    seniority_level: str | None = None
    bank_account: str | None = None
    tax_residence: str | None = None
    tax_discount_children: int | None = None
    tax_discount_spouse: bool | None = None
    student_loan: bool | None = None
    pension_pillar_3: bool | None = None
    pension_employer_pct: float | None = None
    health_insurer_code: str | None = None
    health_insurer_valid_from: date | None = None
    title: str | None = None
    birth_place: str | None = None
    work_addr_street: str | None = None
    work_addr_city: str | None = None
    work_addr_zip: str | None = None
    ico: str | None = None
    epc: str | None = None
    iban: str | None = None
    swift: str | None = None
    discord_name: str | None = None
    contract_types: list[str] = []

    model_config = {"from_attributes": True}


class AmendmentOut(BaseModel):
    amendment_id: str
    valid_from: date
    description: str
    document_file: str | None = None
    model_config = {"from_attributes": True}


class ContractOut(BaseModel):
    contract_id: str
    employee_id: str
    employer: str | None = None
    contract_type: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    weekly_hours: float
    notice_period_days: int
    probation_end_date: date | None = None
    non_compete_months: int | None = None
    remote_allowed: bool | None = None
    hourly_rate: float | None = None
    monthly_rate: float | None = None
    rate_currency: str | None = None
    signed_date: date | None = None
    document_file: str | None = None
    gdpr_consent: bool
    amendments: list[AmendmentOut] = []
    model_config = {"from_attributes": True}


class PayrollOut(BaseModel):
    payroll_id: str
    employee_id: str
    period_year: int
    period_month: int
    gross_salary: float
    salary_currency: str
    bonus: float | None = None
    bonus_type: str | None = None
    overtime_pay: float | None = None
    tax_deducted: float
    social_insurance_employee: float
    social_insurance_employer: float
    health_insurance_employee: float
    health_insurance_employer: float
    net_salary: float
    payment_date: date
    hours: float | None = None
    hourly_rate: float | None = None
    company: str | None = None
    contract_type: str | None = None
    payslip_file: str | None = None
    model_config = {"from_attributes": True}


class SalaryChangeOut(BaseModel):
    change_id: str
    employee_id: str
    change_date: date
    old_gross: float
    new_gross: float
    reason: str
    approved_by: str
    note: str | None = None
    model_config = {"from_attributes": True}


class DocumentOut(BaseModel):
    document_id: str
    employee_id: str
    contract_id: str | None = None
    doc_type: str
    file: str
    uploaded_at: datetime
    expiry_date: date | None = None
    signed_by_employee: bool | None = None
    signed_by_hr: bool | None = None
    note: str | None = None
    model_config = {"from_attributes": True}


# ── Helpers ──

def _employee_to_out(e: Employee) -> EmployeeOut:
    addr = None
    if e.addr_street or e.addr_city or e.addr_zip:
        addr = AddressSchema(street=e.addr_street or "", city=e.addr_city or "", zip=e.addr_zip or "", country=e.addr_country or "CZ")
    mail = None
    if e.mail_street:
        mail = AddressSchema(street=e.mail_street, city=e.mail_city or "", zip=e.mail_zip or "", country=e.mail_country or "CZ")
    data = {c.key: getattr(e, c.key) for c in Employee.__table__.columns}
    data["address_permanent"] = addr
    data["address_mailing"] = mail
    # Remove flat address fields
    for k in ("addr_street", "addr_city", "addr_zip", "addr_country", "mail_street", "mail_city", "mail_zip", "mail_country", "created_at"):
        data.pop(k, None)
    return EmployeeOut(**data)


# ── Delete all ──

@router.delete("/hr/employees")
async def delete_all_employees(db: AsyncSession = Depends(get_db)):
    await db.execute(delete(EmployeeDocument))
    await db.execute(delete(SalaryChange))
    await db.execute(delete(PayrollRecord))
    await db.execute(delete(Amendment))
    await db.execute(delete(Contract))
    await db.execute(delete(Employee))
    await db.commit()
    return {"deleted": True}


# ── Delete single employee ──

@router.delete("/hr/employees/{employee_id}")
async def delete_employee(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).where(Employee.employee_id == employee_id))
    emp = result.scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    from app.models.onboarding import OnboardingCandidate
    await db.execute(delete(EmployeeProjectHours).where(EmployeeProjectHours.employee_id == employee_id))
    await db.execute(delete(EmployeeDocument).where(EmployeeDocument.employee_id == employee_id))
    await db.execute(delete(SalaryChange).where(SalaryChange.employee_id == employee_id))
    await db.execute(delete(PayrollRecord).where(PayrollRecord.employee_id == employee_id))
    # Unlink onboarding candidates
    from sqlalchemy import update
    await db.execute(update(OnboardingCandidate).where(OnboardingCandidate.employee_id == employee_id).values(employee_id=None))
    # Delete amendments via contracts
    contracts_q = await db.execute(select(Contract.contract_id).where(Contract.employee_id == employee_id))
    contract_ids = [r[0] for r in contracts_q.fetchall()]
    if contract_ids:
        await db.execute(delete(Amendment).where(Amendment.contract_id.in_(contract_ids)))
    await db.execute(delete(Contract).where(Contract.employee_id == employee_id))
    await db.execute(delete(Employee).where(Employee.employee_id == employee_id))
    await db.commit()
    return {"deleted": True}


# ── Employees ──

@router.get("/hr/employees")
async def list_employees(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).order_by(Employee.last_name))
    employees = result.scalars().all()

    # Fetch active contracts per employee
    today = date.today()
    contracts_result = await db.execute(
        select(Contract.employee_id, Contract.contract_type)
        .where(Contract.contract_type.isnot(None))
        .where((Contract.valid_to.is_(None)) | (Contract.valid_to >= today))
    )
    emp_contracts: dict[str, list[str]] = {}
    for eid, ctype in contracts_result.fetchall():
        emp_contracts.setdefault(eid, [])
        if ctype not in emp_contracts[eid]:
            emp_contracts[eid].append(ctype)

    out = []
    for e in employees:
        emp_out = _employee_to_out(e)
        emp_out.contract_types = emp_contracts.get(e.employee_id, [])
        out.append(emp_out)
    return {"employees": out}


@router.get("/hr/employees/{employee_id}")
async def get_employee(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).where(Employee.employee_id == employee_id))
    emp = result.scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return _employee_to_out(emp)


@router.post("/hr/employees")
async def create_employee(data: EmployeeCreate, db: AsyncSession = Depends(get_db)):
    emp = Employee(
        first_name=data.first_name,
        last_name=data.last_name,
        maiden_name=data.maiden_name,
        birth_date=data.birth_date,
        birth_number=data.birth_number,
        personal_id_type=data.personal_id_type,
        personal_id_number=data.personal_id_number,
        nationality=data.nationality,
        gender=data.gender,
        email_work=data.email_work,
        email_personal=data.email_personal,
        phone_work=data.phone_work,
        phone_personal=data.phone_personal,
        addr_street=data.address_permanent.street if data.address_permanent else None,
        addr_city=data.address_permanent.city if data.address_permanent else None,
        addr_zip=data.address_permanent.zip if data.address_permanent else None,
        addr_country=data.address_permanent.country if data.address_permanent else None,
        mail_street=data.address_mailing.street if data.address_mailing else None,
        mail_city=data.address_mailing.city if data.address_mailing else None,
        mail_zip=data.address_mailing.zip if data.address_mailing else None,
        mail_country=data.address_mailing.country if data.address_mailing else None,
        emergency_contact_name=data.emergency_contact_name,
        emergency_contact_phone=data.emergency_contact_phone,
        hire_date=data.hire_date,
        status="Probation",
        department=data.department,
        position=data.position,
        employment_type=data.employment_type,
        work_location=data.work_location,
        seniority_level=data.seniority_level,
        bank_account=data.bank_account,
        tax_residence=data.tax_residence,
        tax_discount_children=data.tax_discount_children,
        tax_discount_spouse=data.tax_discount_spouse,
        health_insurer_code=data.health_insurer_code,
        health_insurer_valid_from=data.health_insurer_valid_from,
    )
    db.add(emp)
    await db.commit()
    await db.refresh(emp)
    return _employee_to_out(emp)


from pydantic import field_validator


class EmployeeUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    maiden_name: str | None = None
    birth_date: date | str | None = None
    birth_number: str | None = None
    personal_id_type: str | None = None
    personal_id_number: str | None = None
    nationality: str | None = None
    gender: str | None = None
    email_work: str | None = None
    email_personal: str | None = None
    phone_work: str | None = None
    phone_personal: str | None = None
    address_permanent: AddressSchema | None = None
    address_mailing: AddressSchema | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    hire_date: date | str | None = None
    end_date: date | str | None = None
    status: str | None = None
    department: str | None = None
    position: str | None = None
    employment_type: str | None = None
    work_location: str | None = None
    seniority_level: str | None = None
    bank_account: str | None = None
    tax_residence: str | None = None
    tax_discount_children: int | str | None = None
    tax_discount_spouse: bool | str | None = None
    student_loan: bool | str | None = None
    pension_pillar_3: bool | str | None = None
    pension_employer_pct: float | str | None = None
    health_insurer_code: str | None = None
    health_insurer_valid_from: date | str | None = None

    @field_validator("birth_date", "hire_date", "end_date", "health_insurer_valid_from", mode="before")
    @classmethod
    def empty_string_to_none_date(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return date.fromisoformat(v)
        return v

    @field_validator("tax_discount_children", mode="before")
    @classmethod
    def empty_string_to_none_int(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return int(v)
        return v

    @field_validator("tax_discount_spouse", "student_loan", "pension_pillar_3", mode="before")
    @classmethod
    def empty_string_to_none_bool(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes")
        return v

    @field_validator("pension_employer_pct", mode="before")
    @classmethod
    def empty_string_to_none_float(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return float(v)
        return v


@router.put("/hr/employees/{employee_id}")
async def update_employee(employee_id: str, data: EmployeeUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).where(Employee.employee_id == employee_id))
    emp = result.scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    updates = data.model_dump(exclude_unset=True)
    # Handle nested address fields
    if "address_permanent" in updates and updates["address_permanent"] is not None:
        addr = updates.pop("address_permanent")
        updates["addr_street"] = addr["street"]
        updates["addr_city"] = addr["city"]
        updates["addr_zip"] = addr["zip"]
        updates["addr_country"] = addr["country"]
    elif "address_permanent" in updates:
        del updates["address_permanent"]

    if "address_mailing" in updates and updates["address_mailing"] is not None:
        mail = updates.pop("address_mailing")
        updates["mail_street"] = mail["street"]
        updates["mail_city"] = mail["city"]
        updates["mail_zip"] = mail["zip"]
        updates["mail_country"] = mail["country"]
    elif "address_mailing" in updates:
        del updates["address_mailing"]

    # Fields that are NOT NULL in the DB — keep original value if empty
    NOT_NULL_FIELDS = {
        "first_name", "last_name", "status", "addr_country", "tax_residence",
    }

    for k, v in updates.items():
        if k in NOT_NULL_FIELDS and (v is None or v == ""):
            continue  # skip: can't set NOT NULL field to null/empty
        if v == "" and k not in NOT_NULL_FIELDS:
            v = None  # nullable field: empty string → None
        setattr(emp, k, v)

    await db.commit()
    await db.refresh(emp)
    return _employee_to_out(emp)


# ── Contracts ──

@router.get("/hr/employees/{employee_id}/contracts")
async def list_contracts(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Contract).where(Contract.employee_id == employee_id).order_by(Contract.valid_from.desc()))
    contracts = result.scalars().all()
    out = []
    for c in contracts:
        amendments_result = await db.execute(select(Amendment).where(Amendment.contract_id == c.contract_id).order_by(Amendment.valid_from))
        amendments = amendments_result.scalars().all()
        co = ContractOut.model_validate(c)
        co.amendments = [AmendmentOut.model_validate(a) for a in amendments]
        out.append(co)
    return {"contracts": out}


class ContractCreate(BaseModel):
    employer: str | None = None
    contract_type: str
    valid_from: date
    valid_to: date | None = None
    weekly_hours: float
    notice_period_days: int
    probation_end_date: date | None = None
    non_compete_months: int | None = None
    remote_allowed: bool | None = None
    hourly_rate: float | None = None
    monthly_rate: float | None = None
    rate_currency: str | None = None
    gdpr_consent: bool = True


@router.post("/hr/employees/{employee_id}/contracts")
async def create_contract(employee_id: str, data: ContractCreate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).where(Employee.employee_id == employee_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")
    contract = Contract(
        employee_id=employee_id,
        employer=data.employer,
        contract_type=data.contract_type,
        valid_from=data.valid_from,
        valid_to=data.valid_to,
        weekly_hours=data.weekly_hours,
        notice_period_days=data.notice_period_days,
        probation_end_date=data.probation_end_date,
        non_compete_months=data.non_compete_months,
        remote_allowed=data.remote_allowed,
        hourly_rate=data.hourly_rate,
        monthly_rate=data.monthly_rate,
        rate_currency=data.rate_currency,
        gdpr_consent=data.gdpr_consent,
    )
    db.add(contract)
    await db.commit()
    await db.refresh(contract)
    co = ContractOut.model_validate(contract)
    co.amendments = []
    return co


class ContractUpdate(BaseModel):
    employer: str | None = None
    contract_type: str | None = None
    valid_from: date | str | None = None
    valid_to: date | str | None = None
    weekly_hours: float | None = None
    notice_period_days: int | None = None
    probation_end_date: date | str | None = None
    non_compete_months: int | str | None = None
    remote_allowed: bool | None = None
    hourly_rate: float | str | None = None
    monthly_rate: float | str | None = None
    rate_currency: str | None = None
    signed_date: date | str | None = None
    gdpr_consent: bool | None = None

    @field_validator("valid_from", "valid_to", "probation_end_date", "signed_date", mode="before")
    @classmethod
    def empty_string_to_none_date(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return date.fromisoformat(v)
        return v

    @field_validator("non_compete_months", mode="before")
    @classmethod
    def empty_string_to_none_int(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return int(v)
        return v

    @field_validator("hourly_rate", "monthly_rate", mode="before")
    @classmethod
    def empty_string_to_none_float(cls, v):
        if v == "" or v is None:
            return None
        if isinstance(v, str):
            return float(v)
        return v


@router.put("/hr/employees/{employee_id}/contracts/{contract_id}")
async def update_contract(employee_id: str, contract_id: str, data: ContractUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Contract).where(Contract.contract_id == contract_id, Contract.employee_id == employee_id)
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")
    updates = data.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if v == "":
            v = None
        setattr(contract, k, v)
    await db.commit()
    await db.refresh(contract)
    amendments_result = await db.execute(select(Amendment).where(Amendment.contract_id == contract_id).order_by(Amendment.valid_from))
    amendments = amendments_result.scalars().all()
    co = ContractOut.model_validate(contract)
    co.amendments = [AmendmentOut.model_validate(a) for a in amendments]
    return co


@router.delete("/hr/employees/{employee_id}/contracts/{contract_id}")
async def delete_contract(employee_id: str, contract_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Contract).where(Contract.contract_id == contract_id, Contract.employee_id == employee_id)
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")
    # Delete linked records first (FK constraints)
    await db.execute(delete(EmployeeDocument).where(EmployeeDocument.contract_id == contract_id))
    await db.execute(delete(Amendment).where(Amendment.contract_id == contract_id))
    # Unlink child contracts (vagónky)
    from sqlalchemy import update
    await db.execute(update(Contract).where(Contract.parent_contract_id == contract_id).values(parent_contract_id=None))
    await db.execute(delete(Contract).where(Contract.contract_id == contract_id))
    await db.commit()
    return {"deleted": True}


# ── Payroll ──

@router.get("/hr/employees/{employee_id}/payroll")
async def list_payroll(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(PayrollRecord)
        .where(PayrollRecord.employee_id == employee_id)
        .order_by(PayrollRecord.period_year.desc(), PayrollRecord.period_month.desc())
    )
    records = result.scalars().all()
    return {"payroll": [PayrollOut.model_validate(r) for r in records]}


class PayrollCreate(BaseModel):
    period_year: int
    period_month: int
    gross_salary: float
    salary_currency: str = "CZK"
    bonus: float | None = None
    bonus_type: str | None = None
    overtime_pay: float | None = None
    tax_deducted: float
    social_insurance_employee: float
    social_insurance_employer: float
    health_insurance_employee: float
    health_insurance_employer: float
    net_salary: float
    payment_date: date


@router.post("/hr/employees/{employee_id}/payroll")
async def create_payroll(employee_id: str, data: PayrollCreate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Employee).where(Employee.employee_id == employee_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Employee not found")
    record = PayrollRecord(
        employee_id=employee_id,
        period_year=data.period_year,
        period_month=data.period_month,
        gross_salary=data.gross_salary,
        salary_currency=data.salary_currency,
        bonus=data.bonus,
        bonus_type=data.bonus_type,
        overtime_pay=data.overtime_pay,
        tax_deducted=data.tax_deducted,
        social_insurance_employee=data.social_insurance_employee,
        social_insurance_employer=data.social_insurance_employer,
        health_insurance_employee=data.health_insurance_employee,
        health_insurance_employer=data.health_insurance_employer,
        net_salary=data.net_salary,
        payment_date=data.payment_date,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return PayrollOut.model_validate(record)


# ── Salary Changes ──

@router.get("/hr/employees/{employee_id}/salary-changes")
async def list_salary_changes(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SalaryChange)
        .where(SalaryChange.employee_id == employee_id)
        .order_by(SalaryChange.change_date.desc())
    )
    changes = result.scalars().all()
    return {"salary_changes": [SalaryChangeOut.model_validate(c) for c in changes]}


# ── Documents ──

@router.get("/hr/employees/{employee_id}/documents")
async def list_documents(employee_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(EmployeeDocument)
        .where(EmployeeDocument.employee_id == employee_id)
        .order_by(EmployeeDocument.uploaded_at.desc())
    )
    docs = result.scalars().all()
    return {"documents": [DocumentOut.model_validate(d) for d in docs]}


# ── Compensation overview ──

class CompensationItem(BaseModel):
    employee_id: str
    contract_id: str
    first_name: str
    last_name: str
    department: str | None = None
    position: str | None = None
    contract_type: str | None = None
    employer: str | None = None
    hourly_rate: float | None = None
    monthly_rate: float | None = None
    rate_currency: str | None = None


@router.get("/hr/compensation")
async def list_compensation(db: AsyncSession = Depends(get_db)):
    emps_result = await db.execute(select(Employee).order_by(Employee.last_name))
    employees = emps_result.scalars().all()
    today = date.today()
    items: list[CompensationItem] = []
    for emp in employees:
        # Find ALL active contracts (valid_from <= today or null, valid_to null or >= today)
        contract_result = await db.execute(
            select(Contract)
            .where(
                and_(
                    Contract.employee_id == emp.employee_id,
                    (Contract.valid_from <= today) | (Contract.valid_from.is_(None)),
                )
            )
            .order_by(Contract.valid_from.desc().nulls_last())
        )
        contracts = contract_result.scalars().all()
        active_contracts = [c for c in contracts if c.valid_to is None or c.valid_to >= today]
        if active_contracts:
            for c in active_contracts:
                items.append(CompensationItem(
                    employee_id=emp.employee_id,
                    contract_id=c.contract_id,
                    first_name=emp.first_name,
                    last_name=emp.last_name,
                    department=emp.department or None,
                    position=emp.position or None,
                    contract_type=c.contract_type or None,
                    employer=c.employer or None,
                    hourly_rate=float(c.hourly_rate) if c.hourly_rate else None,
                    monthly_rate=float(c.monthly_rate) if c.monthly_rate else None,
                    rate_currency=c.rate_currency or None,
                ))
        else:
            # Employee with no active contract — still show them
            items.append(CompensationItem(
                employee_id=emp.employee_id,
                contract_id="",
                first_name=emp.first_name,
                last_name=emp.last_name,
                department=emp.department or None,
                position=emp.position or None,
                contract_type=None,
                employer=None,
                hourly_rate=None,
                monthly_rate=None,
                rate_currency=None,
            ))
    return {"compensation": items}


# ── Project Hours ──

@router.get("/hr/employees/{employee_id}/project-hours")
async def list_project_hours(employee_id: str, db: AsyncSession = Depends(get_db)):
    """Return project hours aggregated to months for display.
    DB stores daily data; we aggregate day → month here."""

    result = await db.execute(
        select(EmployeeProjectHours)
        .where(EmployeeProjectHours.employee_id == employee_id)
        .order_by(EmployeeProjectHours.period_date)
    )
    records = result.scalars().all()

    # Aggregate days → months
    monthly: dict[tuple[int, int, str], float] = {}
    for r in records:
        key = (r.period_date.year, r.period_date.month, r.project_name)
        monthly[key] = monthly.get(key, 0) + float(r.total_hours)

    items = [
        {
            "period_year": y,
            "period_month": m,
            "project_name": p,
            "total_hours": round(h, 2),
        }
        for (y, m, p), h in sorted(monthly.items(), reverse=True)
    ]
    return {"project_hours": items}


@router.get("/hr/resource-allocation")
async def resource_allocation(
    db: AsyncSession = Depends(get_db),
    employee_ids: str | None = None,
):
    """Aggregated project hours per ISO week across all employees (for stream graph)."""
    result = await db.execute(
        select(EmployeeProjectHours)
        .order_by(EmployeeProjectHours.period_year, EmployeeProjectHours.period_week)
    )
    records = result.scalars().all()

    # Optional employee filter
    emp_filter = set(employee_ids.split(",")) if employee_ids is not None else None

    # Also return list of employees who have data
    emp_ids_in_data: set[str] = set()
    for r in records:
        emp_ids_in_data.add(r.employee_id)

    emp_result = await db.execute(select(Employee))
    all_emps = emp_result.scalars().all()
    people = sorted([
        {"employee_id": e.employee_id, "name": f"{e.first_name} {e.last_name}"}
        for e in all_emps if e.employee_id in emp_ids_in_data
    ], key=lambda x: x["name"])

    # Aggregate: {(year, week, project)} → total_hours
    agg: dict[tuple[int, int, str], float] = {}
    for r in records:
        if r.project_name == "No Project":
            continue
        if emp_filter and r.employee_id not in emp_filter:
            continue
        key = (r.period_year, r.period_week, r.project_name)
        agg[key] = agg.get(key, 0) + float(r.total_hours)

    # Collect weeks and projects
    weeks_set: set[str] = set()
    project_totals: dict[str, float] = {}
    for (y, w, p), hours in agg.items():
        weeks_set.add(f"{y}-W{str(w).zfill(2)}")
        project_totals[p] = project_totals.get(p, 0) + hours

    weeks = sorted(weeks_set)

    # All projects sorted by total hours descending
    sorted_projects = sorted(project_totals.items(), key=lambda x: -x[1])

    # Build series: project → [hours per week]
    series: list[dict] = []
    for proj, _ in sorted_projects:
        values = []
        for week in weeks:
            y, w = int(week[:4]), int(week[6:])
            values.append(round(agg.get((y, w, proj), 0), 2))
        series.append({"project": proj, "values": values})

    return {"weeks": weeks, "series": series, "people": people}


@router.get("/hr/team-allocation")
async def team_allocation(db: AsyncSession = Depends(get_db)):
    """Per-employee, per-week, per-project hours for bubble chart."""
    result = await db.execute(
        select(EmployeeProjectHours)
        .order_by(EmployeeProjectHours.period_year, EmployeeProjectHours.period_week)
    )
    records = result.scalars().all()

    # Get employee names
    emp_result = await db.execute(select(Employee))
    all_employees = {e.employee_id: f"{e.first_name} {e.last_name}" for e in emp_result.scalars().all()}

    weeks_set: set[str] = set()
    people_set: set[str] = set()
    project_totals: dict[str, float] = {}
    bubbles_raw: list[tuple[str, str, str, float]] = []  # (week, person, project, hours)

    for r in records:
        if r.project_name == "No Project":
            continue
        week = f"{r.period_year}-W{str(r.period_week).zfill(2)}"
        person = all_employees.get(r.employee_id, r.employee_id[:8])
        hours = float(r.total_hours)
        weeks_set.add(week)
        people_set.add(person)
        project_totals[person + "::" + r.project_name] = project_totals.get(person + "::" + r.project_name, 0) + hours
        # Aggregate per person×week (sum across projects for size, keep project for color)

    weeks = sorted(weeks_set)
    people = sorted(people_set)

    # Aggregate: per (person, week, project) → hours
    agg: dict[tuple[str, str, str], float] = {}
    for r in records:
        if r.project_name == "No Project":
            continue
        week = f"{r.period_year}-W{str(r.period_week).zfill(2)}"
        person = all_employees.get(r.employee_id, r.employee_id[:8])
        key = (person, week, r.project_name)
        agg[key] = agg.get(key, 0) + float(r.total_hours)

    # Collect all projects for color mapping
    all_projects: set[str] = set()
    for (_, _, p) in agg:
        all_projects.add(p)

    bubbles = [
        {
            "person": person,
            "week": week,
            "project": project,
            "hours": round(hours, 2),
        }
        for (person, week, project), hours in agg.items()
        if hours > 0
    ]

    return {
        "weeks": weeks,
        "people": people,
        "projects": sorted(all_projects),
        "bubbles": bubbles,
    }


@router.get("/hr/team-payrolls")
async def team_payrolls(db: AsyncSession = Depends(get_db)):
    """Payroll data aggregated by employee × month for pivot table."""
    result = await db.execute(
        select(PayrollRecord)
        .order_by(PayrollRecord.period_year, PayrollRecord.period_month)
    )
    records = result.scalars().all()

    # Get employee names
    emp_result = await db.execute(select(Employee))
    employees = {e.employee_id: f"{e.first_name} {e.last_name}" for e in emp_result.scalars().all()}

    # Aggregate: {employee_name: {YYYY-MM: total_gross}}
    data: dict[str, dict[str, float]] = {}
    months_set: set[str] = set()
    for r in records:
        name = employees.get(r.employee_id, r.employee_id)
        month_key = f"{r.period_year}-{str(r.period_month).zfill(2)}"
        months_set.add(month_key)
        if name not in data:
            data[name] = {}
        data[name][month_key] = data[name].get(month_key, 0) + float(r.gross_salary)

    months = sorted(months_set)
    rows = [
        {"employee": name, "months": month_data}
        for name, month_data in sorted(data.items())
    ]

    return {"months": months, "rows": rows}


@router.get("/hr/project-costs")
async def project_costs(
    db: AsyncSession = Depends(get_db),
    employee_ids: str | None = None,
):
    """Project costs: hours × hourly_rate per project per week."""
    from app import toggl

    emp_filter = set(employee_ids.split(",")) if employee_ids is not None else None

    # 1. Get all project hours
    result = await db.execute(
        select(EmployeeProjectHours)
        .order_by(EmployeeProjectHours.period_year, EmployeeProjectHours.period_week)
    )
    all_records = result.scalars().all()
    records = [r for r in all_records if not emp_filter or r.employee_id in emp_filter]

    # Build people list for filter UI
    emp_ids_in_data: set[str] = set()
    for r in all_records:
        emp_ids_in_data.add(r.employee_id)
    emp_result2 = await db.execute(select(Employee))
    all_emps2 = emp_result2.scalars().all()
    people = sorted([
        {"employee_id": e.employee_id, "name": f"{e.first_name} {e.last_name}"}
        for e in all_emps2 if e.employee_id in emp_ids_in_data
    ], key=lambda x: x["name"])

    # 2. Get project → client mapping from Toggl (cached)
    CLIENT_TO_EMPLOYER = await _get_client_to_employer(db)
    proj_client: dict[str, str] = {}
    try:
        projects = await toggl.get_workspace_projects()
        for p in projects:
            proj_client[p["name"]] = p.get("client_name") or "Other"
    except Exception:
        pass

    # 3. Build employee rate lookups from contracts
    contract_result = await db.execute(select(Contract))
    all_contracts = contract_result.scalars().all()

    # 3. Group contracts by (employee_id, employer) with validity periods
    from datetime import date as date_cls, timedelta

    # emp_contracts[(eid, employer)] = [(valid_from, valid_to, hourly_rate, monthly_rate), ...]
    emp_contracts_map: dict[tuple[str, str], list] = {}
    for c in all_contracts:
        if c.contract_type not in ("B2B", "DPP") or not c.employer:
            continue
        key = (c.employee_id, c.employer)
        if key not in emp_contracts_map:
            emp_contracts_map[key] = []
        emp_contracts_map[key].append({
            "valid_from": c.valid_from,
            "valid_to": c.valid_to,
            "hourly_rate": float(c.hourly_rate) if c.hourly_rate else None,
            "monthly_rate": float(c.monthly_rate) if c.monthly_rate and c.contract_type == "B2B" else None,
        })

    def _find_rate_for_month(eid: str, employer: str, month_key: str) -> tuple[float | None, float | None]:
        """Find hourly_rate and monthly_rate from the contract valid in given month."""
        year, mon = int(month_key[:4]), int(month_key[5:])
        month_start = date_cls(year, mon, 1)
        if mon == 12:
            month_end = date_cls(year + 1, 1, 1)
        else:
            month_end = date_cls(year, mon + 1, 1)

        contracts = emp_contracts_map.get((eid, employer), [])
        # Find contract valid in this month (latest valid_from wins)
        best = None
        for c in contracts:
            vf = c["valid_from"]
            vt = c["valid_to"]
            if vf and vf >= month_end:
                continue  # starts after this month
            if vt and vt < month_start:
                continue  # ended before this month
            if best is None or (vf and (best["valid_from"] is None or vf > best["valid_from"])):
                best = c
        if best:
            return best["hourly_rate"], best["monthly_rate"]
        return None, None

    # 3b. For fix-fee employees, compute effective hourly rate per month
    emp_month_hours: dict[tuple[str, str], float] = {}
    for r in records:
        hours = float(r.total_hours)
        if hours <= 0:
            continue
        month_key = f"{r.period_date.year}-{r.period_date.month:02d}"
        emp_month_hours[(r.employee_id, month_key)] = emp_month_hours.get((r.employee_id, month_key), 0) + hours

    # 4. Calculate cost per (project, week)
    agg: dict[tuple[int, int, str], float] = {}
    for r in records:
        if r.project_name == "No Project":
            continue

        hours = float(r.total_hours)
        if hours <= 0:
            continue

        month_key = f"{r.period_date.year}-{r.period_date.month:02d}"

        client = proj_client.get(r.project_name, "Other")
        employer = CLIENT_TO_EMPLOYER.get(client)

        rate = 0.0
        if employer:
            hourly, monthly = _find_rate_for_month(r.employee_id, employer, month_key)
            if hourly:
                rate = hourly
            elif monthly:
                total_h = emp_month_hours.get((r.employee_id, month_key), 0)
                rate = monthly / total_h if total_h > 0 else 0
        if rate == 0.0:
            # Fallback: try any employer for this employee
            for (eid, emp), _ in emp_contracts_map.items():
                if eid != r.employee_id:
                    continue
                hourly, monthly = _find_rate_for_month(r.employee_id, emp, month_key)
                if hourly:
                    rate = hourly
                    break
                elif monthly:
                    total_h = emp_month_hours.get((r.employee_id, month_key), 0)
                    if total_h > 0:
                        rate = monthly / total_h
                        break

        cost = round(hours * rate, 2)
        key = (r.period_year, r.period_week, r.project_name)
        agg[key] = agg.get(key, 0) + cost

    # 5. Build response (same structure as resource-allocation)
    weeks_set: set[str] = set()
    project_totals: dict[str, float] = {}
    for (y, w, p), cost in agg.items():
        weeks_set.add(f"{y}-W{str(w).zfill(2)}")
        project_totals[p] = project_totals.get(p, 0) + cost

    weeks = sorted(weeks_set)
    sorted_projects = sorted(project_totals.items(), key=lambda x: -x[1])

    series: list[dict] = []
    for proj, _ in sorted_projects:
        values = []
        for week in weeks:
            y, w = int(week[:4]), int(week[6:])
            values.append(round(agg.get((y, w, proj), 0), 2))
        series.append({"project": proj, "values": values})

    return {"weeks": weeks, "series": series, "people": people}


# ── Project Revenue ──

@router.post("/hr/project-revenue/import-csv")
async def import_project_revenue_csv(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Import project revenues from CSV. Columns: label, YYYY-MM, YYYY-MM, ...
    Replaces all existing revenue data."""
    import csv
    import io

    content = await file.read()
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    if not reader.fieldnames or "label" not in reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV must have a 'label' column")

    month_cols = [c for c in reader.fieldnames if c != "label"]

    rows_parsed: list[tuple[str, int, int, float]] = []
    for row in reader:
        label = row.get("label", "").strip()
        if not label:
            continue
        for col in month_cols:
            val = (row.get(col) or "").strip()
            if not val:
                continue
            try:
                amount = float(val)
            except ValueError:
                continue
            parts = col.split("-")
            if len(parts) != 2:
                continue
            try:
                year, month = int(parts[0]), int(parts[1])
            except ValueError:
                continue
            rows_parsed.append((label, year, month, amount))

    # Delete all existing revenue data and insert new
    await db.execute(delete(ProjectRevenue))
    for label, year, month, amount in rows_parsed:
        db.add(ProjectRevenue(
            project_name=label,
            period_year=year,
            period_month=month,
            amount=amount,
        ))
    await db.commit()

    return {"imported": len(rows_parsed)}


@router.get("/hr/project-revenue")
async def list_project_revenue(db: AsyncSession = Depends(get_db)):
    """Return all project revenues."""
    result = await db.execute(
        select(ProjectRevenue)
        .order_by(ProjectRevenue.period_year, ProjectRevenue.period_month)
    )
    records = result.scalars().all()

    months_set: set[str] = set()
    project_data: dict[str, dict[str, float]] = {}
    for r in records:
        key = f"{r.period_year}-{str(r.period_month).zfill(2)}"
        months_set.add(key)
        if r.project_name not in project_data:
            project_data[r.project_name] = {}
        project_data[r.project_name][key] = float(r.amount)

    months = sorted(months_set)
    rows = []
    for proj in sorted(project_data.keys()):
        total = sum(project_data[proj].values())
        rows.append({
            "project": proj,
            "months": project_data[proj],
            "total": round(total, 2),
        })

    grand_total = sum(r["total"] for r in rows)
    col_totals: dict[str, float] = {}
    for m in months:
        col_totals[m] = round(sum(project_data.get(p, {}).get(m, 0) for p in project_data), 2)

    return {"months": months, "rows": rows, "col_totals": col_totals, "grand_total": round(grand_total, 2)}


# ── Project Mapping ──

@router.get("/hr/project-mapping")
async def get_project_mapping(db: AsyncSession = Depends(get_db)):
    """Return all Toggl projects with their revenue label mapping.
    Auto-creates mappings for new projects (case-insensitive name match)."""

    # All distinct Toggl project names from project_hours
    ph_result = await db.execute(
        select(EmployeeProjectHours.project_name).distinct()
    )
    toggl_projects = sorted({r[0] for r in ph_result.all() if r[0] != "No Project"})

    # All revenue labels
    rev_result = await db.execute(
        select(ProjectRevenue.project_name).distinct()
    )
    revenue_labels = sorted({r[0] for r in rev_result.all()})

    # Existing mappings
    map_result = await db.execute(select(ProjectMapping))
    existing = {m.toggl_project: m.revenue_label for m in map_result.scalars().all()}

    # Auto-match new projects by case-insensitive substring
    rev_lower = {r.lower(): r for r in revenue_labels}
    new_mappings = []
    for tp in toggl_projects:
        if tp in existing:
            continue
        # Try exact match (case-insensitive)
        match = rev_lower.get(tp.lower())
        if not match:
            # Try if revenue label is substring of project name
            for rl, rv in rev_lower.items():
                if rl in tp.lower() or tp.lower() in rl:
                    match = rv
                    break
        mapping = ProjectMapping(toggl_project=tp, revenue_label=match)
        db.add(mapping)
        existing[tp] = match
        new_mappings.append(tp)

    if new_mappings:
        await db.commit()

    # Build response
    mappings = [
        {"toggl_project": tp, "revenue_label": existing.get(tp)}
        for tp in toggl_projects
    ]

    return {"mappings": mappings, "revenue_labels": revenue_labels}


@router.put("/hr/project-mapping")
async def save_project_mapping(
    data: list[dict],
    db: AsyncSession = Depends(get_db),
):
    """Save project mappings. Expects [{toggl_project, revenue_label}, ...]."""
    for item in data:
        tp = item.get("toggl_project")
        rl = item.get("revenue_label")  # None = internal
        if not tp:
            continue
        result = await db.execute(
            select(ProjectMapping).where(ProjectMapping.toggl_project == tp)
        )
        existing = result.scalar_one_or_none()
        if existing:
            existing.revenue_label = rl
        else:
            db.add(ProjectMapping(toggl_project=tp, revenue_label=rl))

    await db.commit()
    return {"saved": len(data)}


# ── Project Profitability ──

@router.get("/hr/project-profitability")
async def project_profitability(db: AsyncSession = Depends(get_db)):
    """Combine revenue, cost (via mapping), and compute profit/margin per customer per month."""
    from app import toggl
    from datetime import timedelta

    # 1. Revenue data
    rev_result = await db.execute(select(ProjectRevenue))
    rev_records = rev_result.scalars().all()
    # revenue[label][YYYY-MM] = amount
    revenue: dict[str, dict[str, float]] = {}
    for r in rev_records:
        key = f"{r.period_year}-{str(r.period_month).zfill(2)}"
        if r.project_name not in revenue:
            revenue[r.project_name] = {}
        revenue[r.project_name][key] = float(r.amount)

    # 2. Project mapping
    map_result = await db.execute(select(ProjectMapping))
    proj_map = {m.toggl_project: m.revenue_label for m in map_result.scalars().all()}

    # 3. Project costs (hours × rates) — same logic as project_costs endpoint
    ph_result = await db.execute(select(EmployeeProjectHours))
    ph_records = ph_result.scalars().all()

    CLIENT_TO_EMPLOYER = await _get_client_to_employer(db)
    proj_client: dict[str, str] = {}
    try:
        projects = await toggl.get_workspace_projects()
        for p in projects:
            proj_client[p["name"]] = p.get("client_name") or "Other"
    except Exception:
        pass

    contract_result = await db.execute(select(Contract))
    all_contracts = contract_result.scalars().all()

    # Reuse _find_rate_for_month from project_costs (same contract validity logic)
    from datetime import date as date_cls

    emp_contracts_map2: dict[tuple[str, str], list] = {}
    for c in all_contracts:
        if c.contract_type not in ("B2B", "DPP") or not c.employer:
            continue
        key = (c.employee_id, c.employer)
        if key not in emp_contracts_map2:
            emp_contracts_map2[key] = []
        emp_contracts_map2[key].append({
            "valid_from": c.valid_from,
            "valid_to": c.valid_to,
            "hourly_rate": float(c.hourly_rate) if c.hourly_rate else None,
            "monthly_rate": float(c.monthly_rate) if c.monthly_rate and c.contract_type == "B2B" else None,
        })

    def _find_rate2(eid: str, employer: str, month_key: str) -> tuple[float | None, float | None]:
        year, mon = int(month_key[:4]), int(month_key[5:])
        month_start = date_cls(year, mon, 1)
        month_end = date_cls(year + 1, 1, 1) if mon == 12 else date_cls(year, mon + 1, 1)
        contracts = emp_contracts_map2.get((eid, employer), [])
        best = None
        for c in contracts:
            vf, vt = c["valid_from"], c["valid_to"]
            if vf and vf >= month_end:
                continue
            if vt and vt < month_start:
                continue
            if best is None or (vf and (best["valid_from"] is None or vf > best["valid_from"])):
                best = c
        return (best["hourly_rate"], best["monthly_rate"]) if best else (None, None)

    # Monthly hours per employee (for fix-fee calculation)
    emp_month_hours2: dict[tuple[str, str], float] = {}
    for r in ph_records:
        hours = float(r.total_hours)
        if hours <= 0:
            continue
        month_key = f"{r.period_date.year}-{r.period_date.month:02d}"
        emp_month_hours2[(r.employee_id, month_key)] = emp_month_hours2.get((r.employee_id, month_key), 0) + hours

    # Compute cost per (revenue_label, month)
    cost: dict[str, dict[str, float]] = {}
    internal_cost: dict[str, float] = {}
    product_cost: dict[str, float] = {}

    for r in ph_records:
        if r.project_name == "No Project":
            continue
        hours = float(r.total_hours)
        if hours <= 0:
            continue

        month_key = f"{r.period_date.year}-{r.period_date.month:02d}"

        client = proj_client.get(r.project_name, "Other")
        employer = CLIENT_TO_EMPLOYER.get(client)

        rate = 0.0
        if employer:
            hourly, monthly = _find_rate2(r.employee_id, employer, month_key)
            if hourly:
                rate = hourly
            elif monthly:
                total_h = emp_month_hours2.get((r.employee_id, month_key), 0)
                rate = monthly / total_h if total_h > 0 else 0
        if rate == 0.0:
            for (eid, emp), _ in emp_contracts_map2.items():
                if eid != r.employee_id:
                    continue
                hourly, monthly = _find_rate2(r.employee_id, emp, month_key)
                if hourly:
                    rate = hourly
                    break
                elif monthly:
                    total_h = emp_month_hours2.get((r.employee_id, month_key), 0)
                    if total_h > 0:
                        rate = monthly / total_h
                        break

        c = round(hours * rate, 2)

        label = proj_map.get(r.project_name)
        if label == "__internal__":
            internal_cost[month_key] = internal_cost.get(month_key, 0) + c
        elif label == "__product__":
            product_cost[month_key] = product_cost.get(month_key, 0) + c
        elif label:
            if label not in cost:
                cost[label] = {}
            cost[label][month_key] = cost[label].get(month_key, 0) + c

    # 4. Collect all months
    all_months: set[str] = set()
    for d in revenue.values():
        all_months.update(d.keys())
    for d in cost.values():
        all_months.update(d.keys())
    all_months.update(internal_cost.keys())
    all_months.update(product_cost.keys())
    months = sorted(all_months)

    # 5. Build customer rows
    all_labels = sorted(set(list(revenue.keys()) + list(cost.keys())))
    customers = []
    for label in all_labels:
        rev_months = revenue.get(label, {})
        cost_months = cost.get(label, {})
        row_revenue: dict[str, float] = {}
        row_cost: dict[str, float] = {}
        row_profit: dict[str, float] = {}
        row_margin: dict[str, float | None] = {}
        total_rev = 0.0
        total_cost = 0.0
        for m in months:
            rv = rev_months.get(m, 0)
            ct = cost_months.get(m, 0)
            pr = rv - ct
            row_revenue[m] = round(rv, 2)
            row_cost[m] = round(ct, 2)
            row_profit[m] = round(pr, 2)
            row_margin[m] = round(pr / rv * 100, 1) if rv > 0 else None
            total_rev += rv
            total_cost += ct
        customers.append({
            "label": label,
            "revenue": row_revenue,
            "cost": row_cost,
            "profit": row_profit,
            "margin": row_margin,
            "total_revenue": round(total_rev, 2),
            "total_cost": round(total_cost, 2),
            "total_profit": round(total_rev - total_cost, 2),
            "total_margin": round((total_rev - total_cost) / total_rev * 100, 1) if total_rev > 0 else None,
        })

    # 6. Totals per month
    totals_revenue: dict[str, float] = {}
    totals_cost: dict[str, float] = {}
    for m in months:
        totals_revenue[m] = round(sum(c["revenue"].get(m, 0) for c in customers), 2)
        totals_cost[m] = round(sum(c["cost"].get(m, 0) for c in customers) + internal_cost.get(m, 0) + product_cost.get(m, 0), 2)

    return {
        "months": months,
        "customers": customers,
        "internal_cost": {m: round(v, 2) for m, v in internal_cost.items()},
        "product_cost": {m: round(v, 2) for m, v in product_cost.items()},
        "totals_revenue": totals_revenue,
        "totals_cost": totals_cost,
    }


# ── Contract Timeline ──

@router.get("/hr/contract-timeline")
async def contract_timeline(db: AsyncSession = Depends(get_db)):
    """Return all contracts with validity periods for timeline visualization."""
    emp_result = await db.execute(select(Employee))
    all_employees = {e.employee_id: f"{e.first_name} {e.last_name}" for e in emp_result.scalars().all()}

    contract_result = await db.execute(
        select(Contract).order_by(Contract.valid_from)
    )
    contracts = contract_result.scalars().all()

    items = []
    for c in contracts:
        if not c.contract_type or not c.employer:
            continue
        items.append({
            "contract_id": c.contract_id,
            "employee_id": c.employee_id,
            "employee_name": all_employees.get(c.employee_id, c.employee_id[:8]),
            "employer": c.employer,
            "contract_type": c.contract_type,
            "valid_from": str(c.valid_from) if c.valid_from else None,
            "valid_to": str(c.valid_to) if c.valid_to else None,
            "hourly_rate": float(c.hourly_rate) if c.hourly_rate else None,
            "monthly_rate": float(c.monthly_rate) if c.monthly_rate else None,
            "rate_currency": c.rate_currency or "CZK",
        })

    people = sorted(set(all_employees[c.employee_id] for c in contracts if c.employee_id in all_employees and c.contract_type and c.employer))

    return {"contracts": items, "people": people}


# ── Dashboard KPIs ──

@router.get("/hr/dashboard-kpis")
async def dashboard_kpis(db: AsyncSession = Depends(get_db)):
    """Aggregated KPIs for the dashboard: people, projects, financials."""
    from app import toggl
    from datetime import timedelta
    import calendar

    now = date.today()
    cur_year, cur_month = now.year, now.month
    prev_month = cur_month - 1 if cur_month > 1 else 12
    prev_year = cur_year if cur_month > 1 else cur_year - 1

    # Employees
    emp_result = await db.execute(select(Employee))
    all_employees = emp_result.scalars().all()
    active_employees = [e for e in all_employees if e.status in ("Employed", "Probation")]

    # Contracts
    contract_result = await db.execute(select(Contract))
    all_contracts = contract_result.scalars().all()
    active_contracts = [c for c in all_contracts if c.contract_type and c.employer and (not c.valid_to or c.valid_to >= now)]
    b2b_count = sum(1 for c in active_contracts if c.contract_type == "B2B")
    dpp_count = sum(1 for c in active_contracts if c.contract_type == "DPP")
    rates = [float(c.hourly_rate) for c in active_contracts if c.hourly_rate]
    avg_rate = round(sum(rates) / len(rates), 0) if rates else 0

    # Project hours — current month
    ph_result = await db.execute(select(EmployeeProjectHours))
    ph_records = ph_result.scalars().all()

    cur_hours = 0.0
    project_hours_cur: dict[str, float] = {}
    employee_hours_cur: dict[str, float] = {}
    active_projects = set()

    for r in ph_records:
        y, m = r.period_date.year, r.period_date.month
        if r.project_name == "No Project":
            continue
        if y == prev_year and m == prev_month:
            h = float(r.total_hours)
            cur_hours += h
            project_hours_cur[r.project_name] = project_hours_cur.get(r.project_name, 0) + h
            employee_hours_cur[r.employee_id] = employee_hours_cur.get(r.employee_id, 0) + h
            active_projects.add(r.project_name)

    # Revenue & Cost — current and previous month
    rev_result = await db.execute(select(ProjectRevenue))
    rev_records = rev_result.scalars().all()
    cur_revenue = sum(float(r.amount) for r in rev_records if r.period_year == prev_year and r.period_month == prev_month)
    prev_revenue = sum(float(r.amount) for r in rev_records if r.period_year == prev_year and r.period_month == prev_month)

    # Cost calculation (simplified — use project_costs logic)
    CLIENT_TO_EMPLOYER = await _get_client_to_employer(db)
    proj_client: dict[str, str] = {}
    try:
        projects = await toggl.get_workspace_projects()
        for p in projects:
            proj_client[p["name"]] = p.get("client_name") or "Other"
    except Exception:
        pass

    emp_contracts_map: dict[tuple[str, str], list] = {}
    for c in all_contracts:
        if c.contract_type not in ("B2B", "DPP") or not c.employer:
            continue
        key = (c.employee_id, c.employer)
        if key not in emp_contracts_map:
            emp_contracts_map[key] = []
        emp_contracts_map[key].append({
            "valid_from": c.valid_from, "valid_to": c.valid_to,
            "hourly_rate": float(c.hourly_rate) if c.hourly_rate else None,
            "monthly_rate": float(c.monthly_rate) if c.monthly_rate and c.contract_type == "B2B" else None,
        })

    def _find_rate_dash(eid, employer, month_key):
        yr, mn = int(month_key[:4]), int(month_key[5:])
        ms = date(yr, mn, 1)
        me = date(yr + 1, 1, 1) if mn == 12 else date(yr, mn + 1, 1)
        best = None
        for c in emp_contracts_map.get((eid, employer), []):
            vf, vt = c["valid_from"], c["valid_to"]
            if vf and vf >= me: continue
            if vt and vt < ms: continue
            if best is None or (vf and (best["valid_from"] is None or vf > best["valid_from"])): best = c
        return (best["hourly_rate"], best["monthly_rate"]) if best else (None, None)

    # Monthly hours per employee
    emp_mh: dict[tuple[str, str], float] = {}
    for r in ph_records:
        h = float(r.total_hours)
        if h <= 0: continue
        y, m = r.period_date.year, r.period_date.month
        mk = f"{y}-{m:02d}"
        emp_mh[(r.employee_id, mk)] = emp_mh.get((r.employee_id, mk), 0) + h

    # Cost per month (last 6 months)
    monthly_cost: dict[str, float] = {}
    monthly_revenue: dict[str, float] = {}
    for r in rev_records:
        mk = f"{r.period_year}-{r.period_month:02d}"
        monthly_revenue[mk] = monthly_revenue.get(mk, 0) + float(r.amount)

    for r in ph_records:
        if r.project_name == "No Project": continue
        h = float(r.total_hours)
        if h <= 0: continue
        y, m = r.period_date.year, r.period_date.month
        mk = f"{y}-{m:02d}"
        client = proj_client.get(r.project_name, "Other")
        employer = CLIENT_TO_EMPLOYER.get(client)
        rate = 0.0
        if employer:
            hourly, monthly = _find_rate_dash(r.employee_id, employer, mk)
            if hourly: rate = hourly
            elif monthly:
                th = emp_mh.get((r.employee_id, mk), 0)
                rate = monthly / th if th > 0 else 0
        if rate == 0.0:
            for (eid, emp), _ in emp_contracts_map.items():
                if eid != r.employee_id: continue
                hourly, monthly = _find_rate_dash(r.employee_id, emp, mk)
                if hourly: rate = hourly; break
                elif monthly:
                    th = emp_mh.get((r.employee_id, mk), 0)
                    if th > 0: rate = monthly / th; break
        monthly_cost[mk] = monthly_cost.get(mk, 0) + round(h * rate, 2)

    cur_mk = f"{prev_year}-{prev_month:02d}"
    cur_cost = monthly_cost.get(cur_mk, 0)
    cur_profit = cur_revenue - cur_cost
    cur_margin = round(cur_profit / cur_revenue * 100, 1) if cur_revenue > 0 else None

    # Last 6 months for chart
    months_6: list[str] = []
    y, m = prev_year, prev_month
    for _ in range(6):
        months_6.insert(0, f"{y}-{m:02d}")
        m -= 1
        if m == 0: m = 12; y -= 1

    rev_cost_chart = {
        "months": months_6,
        "revenue": [round(monthly_revenue.get(mk, 0), 0) for mk in months_6],
        "cost": [round(monthly_cost.get(mk, 0), 0) for mk in months_6],
    }

    # Project mix — top projects by hours this month
    sorted_projects = sorted(project_hours_cur.items(), key=lambda x: -x[1])
    project_mix = [{"project": p, "hours": round(h, 1)} for p, h in sorted_projects[:8]]

    # Top 5 by profit (revenue - cost per mapped project)
    map_result = await db.execute(select(ProjectMapping))
    proj_map = {pm.toggl_project: pm.revenue_label for pm in map_result.scalars().all()}

    # Aggregate cost by revenue label
    label_cost: dict[str, float] = {}
    for r in ph_records:
        if r.project_name == "No Project": continue
        h = float(r.total_hours)
        if h <= 0: continue
        label = proj_map.get(r.project_name)
        if not label or label.startswith("__"): continue
        y, m = r.period_date.year, r.period_date.month
        client = proj_client.get(r.project_name, "Other")
        employer = CLIENT_TO_EMPLOYER.get(client)
        mk = f"{y}-{m:02d}"
        rate = 0.0
        if employer:
            hourly, monthly = _find_rate_dash(r.employee_id, employer, mk)
            if hourly: rate = hourly
            elif monthly:
                th = emp_mh.get((r.employee_id, mk), 0)
                rate = monthly / th if th > 0 else 0
        label_cost[label] = label_cost.get(label, 0) + round(h * rate, 2)

    label_rev: dict[str, float] = {}
    for r in rev_records:
        label_rev[r.project_name] = label_rev.get(r.project_name, 0) + float(r.amount)

    all_labels = set(list(label_rev.keys()) + list(label_cost.keys()))
    top_profit = sorted([
        {"label": l, "revenue": round(label_rev.get(l, 0), 0), "cost": round(label_cost.get(l, 0), 0), "profit": round(label_rev.get(l, 0) - label_cost.get(l, 0), 0)}
        for l in all_labels
    ], key=lambda x: -x["profit"])[:5]

    # Team utilization — hours per person this month
    emp_names = {e.employee_id: f"{e.first_name} {e.last_name}" for e in all_employees}
    team_util = sorted([
        {"name": emp_names.get(eid, eid[:8]), "hours": round(h, 1)}
        for eid, h in employee_hours_cur.items()
    ], key=lambda x: -x["hours"])

    # YTD: January of current year through previous month
    ytd_revenue = 0.0
    ytd_cost = 0.0
    ytd_hours = 0.0
    for m in range(1, cur_month):  # up to but not including current month
        mk = f"{cur_year}-{m:02d}"
        ytd_revenue += monthly_revenue.get(mk, 0)
        ytd_cost += monthly_cost.get(mk, 0)
    for r in ph_records:
        if r.project_name == "No Project":
            continue
        y, mo = r.period_date.year, r.period_date.month
        if y == cur_year and mo < cur_month:
            ytd_hours += float(r.total_hours)

    ytd_profit = ytd_revenue - ytd_cost
    ytd_margin = round(ytd_profit / ytd_revenue * 100, 1) if ytd_revenue > 0 else None

    return {
        "people": {
            "active_employees": len(active_employees),
            "active_contracts": len(active_contracts),
            "b2b_count": b2b_count,
            "dpp_count": dpp_count,
            "avg_rate": avg_rate,
        },
        "projects": {
            "total_hours": round(cur_hours, 1),
            "active_projects": len(active_projects),
        },
        "financials": {
            "revenue": round(cur_revenue, 0),
            "cost": round(cur_cost, 0),
            "profit": round(cur_profit, 0),
            "margin": cur_margin,
        },
        "ytd": {
            "revenue": round(ytd_revenue, 0),
            "cost": round(ytd_cost, 0),
            "profit": round(ytd_profit, 0),
            "margin": ytd_margin,
            "hours": round(ytd_hours, 1),
            "year": cur_year,
        },
        "rev_cost_chart": rev_cost_chart,
        "project_mix": project_mix,
        "top_profit": top_profit,
        "team_util": team_util,
    }


# ── Document Upload & Preview ──

@router.post("/hr/employees/{employee_id}/documents/upload")
async def upload_document(
    employee_id: str,
    file: UploadFile = File(...),
    doc_type: str = "smlouva",
    contract_id: str | None = None,
    note: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Upload a PDF document for an employee, optionally linked to a contract."""
    from app import minio_client
    import uuid

    # Verify employee exists
    emp = (await db.execute(select(Employee).where(Employee.employee_id == employee_id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Read file
    data = await file.read()
    content_type = file.content_type or "application/pdf"
    ext = file.filename.rsplit(".", 1)[-1] if file.filename and "." in file.filename else "pdf"
    key = f"documents/{employee_id}/{uuid.uuid4()}.{ext}"

    # Upload to MinIO
    await minio_client.upload_file(key, data, content_type)

    # Create DB record
    doc = EmployeeDocument(
        employee_id=employee_id,
        contract_id=contract_id,
        doc_type=doc_type,
        file=key,
        note=note,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    return DocumentOut.model_validate(doc)


@router.get("/hr/documents/{document_id}/preview")
async def preview_document(document_id: str, db: AsyncSession = Depends(get_db)):
    """Serve a document file for inline preview."""
    from app import minio_client
    from fastapi.responses import Response

    doc = (await db.execute(select(EmployeeDocument).where(EmployeeDocument.document_id == document_id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    data, content_type = await minio_client.get_file(doc.file)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f"inline; filename={doc.file.split('/')[-1]}"},
    )


@router.delete("/hr/documents/{document_id}")
async def delete_document(document_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a document."""
    from app import minio_client

    doc = (await db.execute(select(EmployeeDocument).where(EmployeeDocument.document_id == document_id))).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        await minio_client.delete_file(doc.file)
    except Exception:
        pass  # file may not exist in MinIO

    await db.execute(delete(EmployeeDocument).where(EmployeeDocument.document_id == document_id))
    await db.commit()
    return {"deleted": True}


# ── Project Hours Summary ──

@router.get("/hr/project-hours-summary")
async def project_hours_summary(db: AsyncSession = Depends(get_db)):
    """Lightweight summary of project hours from DB for display after import."""
    result = await db.execute(
        select(EmployeeProjectHours)
        .order_by(EmployeeProjectHours.period_date)
    )
    records = result.scalars().all()

    emp_result = await db.execute(select(Employee))
    emp_names = {e.employee_id: f"{e.first_name} {e.last_name}" for e in emp_result.scalars().all()}

    # Aggregate per person per project
    agg: dict[tuple[str, str], float] = {}
    for r in records:
        name = emp_names.get(r.employee_id, r.employee_id[:8])
        key = (name, r.project_name)
        agg[key] = agg.get(key, 0) + float(r.total_hours)

    rows = [
        {"name": name, "project": proj, "hours": round(hours, 2)}
        for (name, proj), hours in sorted(agg.items())
    ]

    return {"rows": rows, "total_records": len(records)}


# ── Anonymize & Export ──

@router.post("/hr/anonymize")
async def anonymize_and_export(db: AsyncSession = Depends(get_db)):
    """Read-only: create anonymized copy of DB and return as ZIP. Original DB is untouched."""
    import random
    import json
    import io
    import zipfile
    from datetime import datetime
    from decimal import Decimal
    from app import minio_client

    def _ser(obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, date):
            return obj.isoformat()
        if isinstance(obj, Decimal):
            return float(obj)
        return str(obj)

    def _row(r) -> dict:
        return {c.key: getattr(r, c.key) for c in r.__table__.columns}

    def _strip(txt: str) -> str:
        """Remove Czech diacritics for email generation."""
        for a, b in [('á','a'),('é','e'),('í','i'),('ó','o'),('ú','u'),('ů','u'),('ý','y'),('ě','e'),('š','s'),('č','c'),('ř','r'),('ž','z'),('ň','n'),('ť','t'),('ď','d')]:
            txt = txt.replace(a, b).replace(a.upper(), b.upper())
        return txt.lower()

    FIRST_NAMES_M = ["Jan", "Petr", "Martin", "Tomáš", "David", "Jakub", "Lukáš", "Marek", "Ondřej", "Filip", "Vojtěch", "Adam", "Karel", "Pavel", "Michal", "Daniel", "Jiří", "Radek", "Štěpán", "Aleš"]
    FIRST_NAMES_F = ["Jana", "Petra", "Eva", "Anna", "Tereza", "Lucie", "Kateřina", "Martina", "Lenka", "Barbora", "Veronika", "Markéta", "Hana", "Simona", "Monika", "Klára", "Zuzana", "Kristýna", "Adéla", "Nikola"]
    LAST_NAMES = ["Novák", "Svoboda", "Dvořák", "Černý", "Procházka", "Kučera", "Veselý", "Horák", "Němec", "Marek", "Pokorný", "Pospíšil", "Hájek", "Králík", "Jelínek", "Růžička", "Beneš", "Fiala", "Sedláček", "Kolář"]
    STREETS = ["Květinová", "Lipová", "Zahradní", "Nádražní", "Sportovní", "Lesní", "Polní", "Hradební", "Říční", "Sokolská"]
    CITIES = ["Praha", "Brno", "Ostrava", "Plzeň", "Liberec", "Olomouc", "České Budějovice", "Hradec Králové", "Pardubice", "Zlín"]

    # ── Read all data (read-only, no modifications to DB) ──
    from app.models.toggl_raw import TogglRawEntry
    from app.models.onboarding import OnboardingCandidate, OnboardingTemplate
    from fastapi.responses import Response

    employees = (await db.execute(select(Employee))).scalars().all()
    contracts = (await db.execute(select(Contract))).scalars().all()
    amendments = (await db.execute(select(Amendment))).scalars().all()
    payrolls = (await db.execute(select(PayrollRecord))).scalars().all()
    salary_changes = (await db.execute(select(SalaryChange))).scalars().all()
    documents = (await db.execute(select(EmployeeDocument))).scalars().all()
    project_hours = (await db.execute(select(EmployeeProjectHours))).scalars().all()
    revenues = (await db.execute(select(ProjectRevenue))).scalars().all()
    mappings = (await db.execute(select(ProjectMapping))).scalars().all()
    raw_entries = (await db.execute(select(TogglRawEntry))).scalars().all()
    onb_templates = (await db.execute(select(OnboardingTemplate))).scalars().all()
    onb_candidates = (await db.execute(select(OnboardingCandidate))).scalars().all()

    # Settings data — include as-is (no anonymization needed)
    from app.models.contract_template import ContractTemplate
    from app.models.company import Company
    from app.models.workflow import Workflow
    from app.models.gallery_image import GalleryImage
    contract_templates = (await db.execute(select(ContractTemplate))).scalars().all()
    companies = (await db.execute(select(Company))).scalars().all()
    workflows = (await db.execute(select(Workflow))).scalars().all()
    gallery_images = (await db.execute(select(GalleryImage))).scalars().all()

    # ── Build name mapping ──
    name_map: dict[str, dict] = {}
    email_map: dict[str, str] = {}  # old_email → new_email
    used_names: set[str] = set()

    for emp in employees:
        for _ in range(100):
            first = random.choice(FIRST_NAMES_M + FIRST_NAMES_F)
            last = random.choice(LAST_NAMES)
            full = f"{first} {last}"
            if full not in used_names:
                used_names.add(full)
                break
        f_stripped = _strip(first)
        l_stripped = _strip(last)
        nm = {
            "first_name": first,
            "last_name": last,
            "email_work": f"{f_stripped}.{l_stripped}@example.com",
            "email_personal": f"{f_stripped}.{l_stripped}@gmail.com",
        }
        name_map[emp.employee_id] = nm
        if emp.email_work:
            email_map[emp.email_work.lower()] = nm["email_work"]
        if emp.email_personal:
            email_map[emp.email_personal.lower()] = nm["email_personal"]

    # ── Anonymize copies ──

    # Employees
    anon_employees = []
    for emp in employees:
        d = _row(emp)
        nm = name_map[emp.employee_id]
        d["first_name"] = nm["first_name"]
        d["last_name"] = nm["last_name"]
        d["maiden_name"] = None
        d["birth_number"] = f"{random.randint(700000, 999999)}/{random.randint(1000, 9999)}"
        if d.get("birth_place"): d["birth_place"] = random.choice(CITIES)
        if d.get("email_work"): d["email_work"] = nm["email_work"]
        if d.get("email_personal"): d["email_personal"] = nm["email_personal"]
        if d.get("phone_work"): d["phone_work"] = f"+420 {random.randint(600,799)} {random.randint(100,999)} {random.randint(100,999)}"
        if d.get("phone_personal"): d["phone_personal"] = f"+420 {random.randint(600,799)} {random.randint(100,999)} {random.randint(100,999)}"
        if d.get("addr_street"): d["addr_street"] = f"{random.choice(STREETS)} {random.randint(1,500)}"
        if d.get("addr_city"): d["addr_city"] = random.choice(CITIES)
        if d.get("addr_zip"): d["addr_zip"] = str(random.randint(10000, 79999))
        if d.get("bank_account"): d["bank_account"] = f"{random.randint(100000,9999999)}/{random.choice(['0100','0300','0600','0800'])}"
        if d.get("ico"): d["ico"] = str(random.randint(10000000, 99999999))
        if d.get("iban"): d["iban"] = f"CZ{random.randint(10,99)}01000000{random.randint(1000000000,9999999999)}"
        if d.get("swift"): d["swift"] = "GIBACZPX"
        if d.get("discord_name"): d["discord_name"] = f"{_strip(nm['first_name'])}{random.randint(100,999)}"
        if d.get("emergency_contact_name"): d["emergency_contact_name"] = f"{random.choice(FIRST_NAMES_M + FIRST_NAMES_F)} {random.choice(LAST_NAMES)}"
        if d.get("emergency_contact_phone"): d["emergency_contact_phone"] = f"+420 {random.randint(600,799)} {random.randint(100,999)} {random.randint(100,999)}"
        anon_employees.append(d)

    # Contracts — adjust rates
    anon_contracts = []
    for c in contracts:
        d = _row(c)
        factor = random.uniform(0.8, 1.2)
        if d.get("hourly_rate"): d["hourly_rate"] = round(float(d["hourly_rate"]) * factor / 10) * 10
        if d.get("monthly_rate"): d["monthly_rate"] = round(float(d["monthly_rate"]) * factor / 1000) * 1000
        anon_contracts.append(d)

    # Payroll — adjust amounts
    anon_payrolls = []
    for p in payrolls:
        d = _row(p)
        factor = random.uniform(0.8, 1.2)
        for k in ("gross_salary", "net_salary", "tax_deducted", "social_insurance_employee", "social_insurance_employer", "health_insurance_employee", "health_insurance_employer"):
            if d.get(k): d[k] = round(float(d[k]) * factor, 2)
        anon_payrolls.append(d)

    # Toggl raw — map names/emails
    anon_raw = []
    for r in raw_entries:
        d = _row(r)
        new_email = email_map.get(d.get("email", "").lower())
        if new_email:
            d["email"] = new_email
            # Find matching name
            for eid, nm in name_map.items():
                if nm["email_work"] == new_email:
                    d["name"] = f"{nm['first_name']} {nm['last_name']}"
                    break
        anon_raw.append(d)

    # Revenue — adjust amounts
    anon_revenues = []
    for r in revenues:
        d = _row(r)
        d["amount"] = round(float(d["amount"]) * random.uniform(0.8, 1.2), 2)
        anon_revenues.append(d)

    # Onboarding candidates
    anon_candidates = []
    for c in onb_candidates:
        d = _row(c)
        first = random.choice(FIRST_NAMES_M + FIRST_NAMES_F)
        last = random.choice(LAST_NAMES)
        d["name"] = f"{first} {last}"
        d["email"] = f"{_strip(first)}.{_strip(last)}@example.com"
        d["answers"] = None
        anon_candidates.append(d)

    # Unchanged tables
    anon_amendments = [_row(a) for a in amendments]
    anon_salary_changes = [_row(s) for s in salary_changes]
    anon_documents = [_row(d) for d in documents]
    anon_project_hours = [_row(p) for p in project_hours]
    anon_mappings = [_row(m) for m in mappings]
    anon_templates = [_row(t) for t in onb_templates]

    # ── Build ZIP ──
    data = {
        "employees": anon_employees,
        "contracts": anon_contracts,
        "amendments": anon_amendments,
        "payroll_records": anon_payrolls,
        "salary_changes": anon_salary_changes,
        "documents": anon_documents,
        "project_hours": anon_project_hours,
        "project_revenues": anon_revenues,
        "project_mappings": anon_mappings,
        "toggl_raw_entries": anon_raw,
        "onboarding_templates": anon_templates,
        "onboarding_candidates": anon_candidates,
        "contract_templates": [_row(t) for t in contract_templates],
        "companies": [_row(c) for c in companies],
        "workflows": [_row(w) for w in workflows],
        "gallery_images": [_row(g) for g in gallery_images],
    }

    json_content = json.dumps(data, default=_ser, ensure_ascii=False, indent=2)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("data.json", json_content)
        # NOTE: No document/gallery files included — they contain real personal data

    buf.seek(0)
    ts = datetime.now().strftime('%Y%m%d-%H%M%S')

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=workforce-hub-demo-{ts}.zip"},
    )
