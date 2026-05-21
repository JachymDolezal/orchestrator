"""CSV import endpoint for employees with optional contract creation."""

import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import Depends, UploadFile, File
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.employee import Employee
from app.models.contract import Contract
from app.routers.internal import router

REQUIRED_FIELDS = {
    "first_name", "last_name",
}

CONTRACT_FIELDS = {
    "hourly_rate", "monthly_rate", "rate_currency", "weekly_hours", "notice_period_days",
}

ALL_FIELDS = REQUIRED_FIELDS | CONTRACT_FIELDS | {
    "nationality", "gender", "email_personal", "phone_personal", "country",
    "work_location", "seniority_level",
    "bank_account", "tax_residence", "health_insurer_code", "health_insurer_valid_from",
    "tax_discount_children", "tax_discount_spouse",
    "maiden_name", "emergency_contact_name", "emergency_contact_phone",
}

VALID_ID_TYPES = {"OP", "pas", "povolení k pobytu"}
VALID_GENDERS = {"muž", "žena", "neuvedeno", ""}
VALID_EMPLOYMENT_TYPES = {"HPP", "DPP", "DPČ", "B2B", "INTERNSHIP"}
_EMPLOYMENT_TYPE_ALIASES = {"IČO": "B2B", "ičo": "B2B"}
VALID_WORK_LOCATIONS = {"office", "remote", "hybrid", ""}
VALID_SENIORITY = {"junior", "mid", "senior", "lead", "manager", ""}
VALID_HEALTH_CODES = {"111", "201", "205", "207", "209", "211", "213", ""}


def _s(val) -> str:
    """Safely convert CSV value to string (handles None from csv.DictReader)."""
    return str(val).strip() if val is not None else ""


class ImportRowError(BaseModel):
    row: int
    field: str
    message: str


class ImportResult(BaseModel):
    imported: int
    errors: list[ImportRowError]


def _parse_date(val: str | None, field: str, row_num: int) -> date | None:
    """Parse date in YYYY-MM-DD or DD.MM.YYYY format, return None if empty."""
    if not val:
        return None
    val = val.strip().replace(" ", "")  # handle "17.11. 2002"
    if not val:
        return None
    # ISO format first (YYYY-MM-DD)
    try:
        return date.fromisoformat(val)
    except ValueError:
        pass
    # Czech date formats: D.M.YYYY, DD.MM.YYYY, D.M.YY
    for fmt in ("%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"row:{row_num}|field:{field}|Neplatný formát data (očekáván YYYY-MM-DD nebo DD.MM.YYYY)")


def _parse_bool(val: str | None) -> bool | None:
    if not val:
        return None
    val = val.strip().lower()
    if val in ("true", "1", "ano", "yes"):
        return True
    if val in ("false", "0", "ne", "no"):
        return False
    if val == "":
        return None
    return None


def _parse_int(val: str | None) -> int | None:
    if not val:
        return None
    val = val.strip()
    if not val:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def _parse_decimal(val: str | None) -> Decimal | None:
    if not val:
        return None
    val = val.strip()
    if not val:
        return None
    try:
        return Decimal(val)
    except InvalidOperation:
        return None


# Default contract values per employment type
_CONTRACT_DEFAULTS: dict[str, dict] = {
    "HPP": {"weekly_hours": Decimal("40"), "notice_period_days": 60},
    "DPP": {"weekly_hours": Decimal("20"), "notice_period_days": 0},
    "B2B": {"weekly_hours": Decimal("40"), "notice_period_days": 30},
}


def _validate_row(row: dict[str, str], row_num: int) -> tuple[dict | None, dict | None, list[ImportRowError]]:
    """Validate a single CSV row. Returns (employee_kwargs, contract_kwargs, errors)."""
    errors: list[ImportRowError] = []

    # Check required fields
    for field in REQUIRED_FIELDS:
        if not _s(row.get(field)):
            errors.append(ImportRowError(row=row_num, field=field, message=f"Povinné pole '{field}' chybí"))

    if errors:
        return None, None, errors

    id_type = _s(row.get("personal_id_type"))
    # personal_id_type is free-text during import (real data often has mixed values)

    gender = _s(row.get("gender"))
    if gender and gender not in VALID_GENDERS:
        errors.append(ImportRowError(row=row_num, field="gender", message=f"Neplatné pohlaví: {gender}"))

    emp_type = _s(row.get("employment_type"))
    emp_type = _EMPLOYMENT_TYPE_ALIASES.get(emp_type, emp_type)  # IČO → B2B
    if emp_type and emp_type not in VALID_EMPLOYMENT_TYPES:
        errors.append(ImportRowError(row=row_num, field="employment_type", message=f"Neplatný typ úvazku: {emp_type}"))

    wl = _s(row.get("work_location"))
    # work_location is free-text during import (allow "online" etc.)

    sl = _s(row.get("seniority_level"))
    # seniority_level is free-text — no enum validation

    hc = _s(row.get("health_insurer_code"))
    if hc and hc not in VALID_HEALTH_CODES:
        errors.append(ImportRowError(row=row_num, field="health_insurer_code", message=f"Neplatný kód ZP: {hc}"))

    # Parse dates
    try:
        birth_date = _parse_date(row.get("birth_date", ""), "birth_date", row_num)
    except ValueError as e:
        parts = str(e).split("|")
        errors.append(ImportRowError(row=row_num, field=parts[1] if len(parts) > 1 else "birth_date", message=parts[2] if len(parts) > 2 else str(e)))
        birth_date = None

    try:
        hire_date = _parse_date(row.get("hire_date", ""), "hire_date", row_num)
    except ValueError as e:
        parts = str(e).split("|")
        errors.append(ImportRowError(row=row_num, field=parts[1] if len(parts) > 1 else "hire_date", message=parts[2] if len(parts) > 2 else str(e)))
        hire_date = None

    hi_valid = None
    hi_val_str = _s(row.get("health_insurer_valid_from"))
    if hi_val_str:
        try:
            hi_valid = _parse_date(hi_val_str, "health_insurer_valid_from", row_num)
        except ValueError as e:
            parts = str(e).split("|")
            errors.append(ImportRowError(row=row_num, field="health_insurer_valid_from", message=parts[2] if len(parts) > 2 else str(e)))

    if errors:
        return None, None, errors

    kwargs = {
        "first_name": _s(row["first_name"]),
        "last_name": _s(row["last_name"]),
        "maiden_name": _s(row.get("maiden_name")) or None,
        "birth_date": birth_date,
        "birth_number": _s(row.get("birth_number")) or None,
        "personal_id_type": id_type or None,
        "personal_id_number": _s(row.get("personal_id_number")) or None,
        "nationality": _s(row.get("nationality")) or None,
        "gender": gender or None,
        "email_work": _s(row.get("email_work")) or None,
        "email_personal": _s(row.get("email_personal")) or None,
        "phone_work": _s(row.get("phone_work")) or None,
        "phone_personal": _s(row.get("phone_personal")) or None,
        "addr_street": _s(row.get("street")) or None,
        "addr_city": _s(row.get("city")) or None,
        "addr_zip": _s(row.get("zip")) or None,
        "addr_country": _s(row.get("country")) or "CZ",
        "emergency_contact_name": _s(row.get("emergency_contact_name")) or None,
        "emergency_contact_phone": _s(row.get("emergency_contact_phone")) or None,
        "hire_date": hire_date,
        "status": "Probation",
        "department": _s(row.get("department")) or None,
        "position": _s(row.get("position")) or None,
        "employment_type": emp_type or None,
        "work_location": wl or None,
        "seniority_level": sl or None,
        "bank_account": _s(row.get("bank_account")) or None,
        "tax_residence": _s(row.get("tax_residence")) or "CZ",
        "tax_discount_children": _parse_int(row.get("tax_discount_children")),
        "tax_discount_spouse": _parse_bool(row.get("tax_discount_spouse")),
        "health_insurer_code": hc or None,
        "health_insurer_valid_from": hi_valid or hire_date,
    }

    # Build contract kwargs
    defaults = _CONTRACT_DEFAULTS.get(emp_type, {}) if emp_type else {}
    hourly_rate = _parse_decimal(row.get("hourly_rate"))
    monthly_rate = _parse_decimal(row.get("monthly_rate"))
    rate_currency = _s(row.get("rate_currency")) or "CZK"
    weekly_hours = _parse_decimal(row.get("weekly_hours")) or defaults.get("weekly_hours", Decimal("40"))
    notice_period_days = _parse_int(row.get("notice_period_days"))
    if notice_period_days is None:
        notice_period_days = defaults.get("notice_period_days", 0)

    probation_end = None
    if emp_type == "HPP" and hire_date:
        probation_end = hire_date + timedelta(days=90)

    contract_kwargs = {
        "contract_type": emp_type or None,
        "valid_from": hire_date,
        "weekly_hours": weekly_hours,
        "notice_period_days": notice_period_days,
        "probation_end_date": probation_end,
        "remote_allowed": wl == "remote" or wl == "hybrid" if wl else None,
        "hourly_rate": hourly_rate,
        "monthly_rate": monthly_rate,
        "rate_currency": rate_currency,
        "gdpr_consent": True,
    }

    return kwargs, contract_kwargs, []


@router.post("/hr/import-csv", response_model=ImportResult)
async def import_csv(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    # Try UTF-8, fallback to latin-1
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text), delimiter=",")

    # Check for semicolon delimiter
    if reader.fieldnames and len(reader.fieldnames) == 1 and ";" in reader.fieldnames[0]:
        text_lines = text.splitlines()
        reader = csv.DictReader(text_lines, delimiter=";")

    all_errors: list[ImportRowError] = []
    rows_to_add: list[tuple[int, Employee, dict]] = []

    for i, row in enumerate(reader, start=2):
        # Normalize field names (strip whitespace, lowercase)
        row = {k.strip().lower(): v for k, v in row.items() if k}
        kwargs, contract_kwargs, row_errors = _validate_row(row, i)
        if row_errors:
            all_errors.extend(row_errors)
        elif kwargs and contract_kwargs:
            rows_to_add.append((i, Employee(**kwargs), contract_kwargs))

    if all_errors:
        return ImportResult(imported=0, errors=all_errors)

    # Check duplicates within CSV (skip empty values)
    seen_bn: dict[str, int] = {}
    seen_email: dict[str, int] = {}
    for row_num, emp, _ckw in rows_to_add:
        if emp.birth_number:
            if emp.birth_number in seen_bn:
                all_errors.append(ImportRowError(
                    row=row_num, field="birth_number",
                    message=f"Duplicitní rodné číslo v CSV (shodný s řádkem {seen_bn[emp.birth_number]})",
                ))
            else:
                seen_bn[emp.birth_number] = row_num

        if emp.email_work:
            email_lower = emp.email_work.lower()
            if email_lower in seen_email:
                all_errors.append(ImportRowError(
                    row=row_num, field="email_work",
                    message=f"Duplicitní pracovní e-mail v CSV (shodný s řádkem {seen_email[email_lower]})",
                ))
            else:
                seen_email[email_lower] = row_num

    # Check duplicates against DB (skip empty values)
    if not all_errors:
        birth_numbers = [emp.birth_number for _, emp, _ in rows_to_add if emp.birth_number]
        emails = [emp.email_work.lower() for _, emp, _ in rows_to_add if emp.email_work]

        existing_bn_set: set[str] = set()
        if birth_numbers:
            existing_bn = await db.execute(
                select(Employee.birth_number).where(Employee.birth_number.in_(birth_numbers))
            )
            existing_bn_set = {r[0] for r in existing_bn.fetchall()}

        existing_email_set: set[str] = set()
        if emails:
            existing_email = await db.execute(
                select(Employee.email_work).where(func.lower(Employee.email_work).in_(emails))
            )
            existing_email_set = {r[0].lower() for r in existing_email.fetchall()}

        for row_num, emp, _ in rows_to_add:
            if emp.birth_number and emp.birth_number in existing_bn_set:
                all_errors.append(ImportRowError(
                    row=row_num, field="birth_number",
                    message=f"Zaměstnanec s rodným číslem '{emp.birth_number}' již existuje v databázi",
                ))
            if emp.email_work and emp.email_work.lower() in existing_email_set:
                all_errors.append(ImportRowError(
                    row=row_num, field="email_work",
                    message=f"Zaměstnanec s e-mailem '{emp.email_work}' již existuje v databázi",
                ))

    if all_errors:
        return ImportResult(imported=0, errors=all_errors)

    for _, emp, contract_kwargs in rows_to_add:
        db.add(emp)
        await db.flush()
        contract = Contract(employee_id=emp.employee_id, **contract_kwargs)
        db.add(contract)
    await db.commit()

    return ImportResult(imported=len(rows_to_add), errors=[])
