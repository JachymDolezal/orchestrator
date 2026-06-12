"""HR tool implementations for the MCP server.

Each function is registered as an MCP tool in main.py.
All DB queries use raw asyncpg — no ORM dependency on backend-hr.
"""

import json
import os
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

import httpx


def _parse_date(value: str) -> date:
    """Parse a date string in ISO (YYYY-MM-DD) or European (DD.MM.YYYY) format."""
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date format: '{value}'. Use YYYY-MM-DD or DD.MM.YYYY.")

from database import get_pool


def _j(data) -> str:
    def _default(obj):
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        if isinstance(obj, Decimal):
            return float(obj)
        return str(obj)

    return json.dumps(data, default=_default, ensure_ascii=False)


async def _resolve_employee(name: str) -> tuple[str | None, str]:
    """Return (employee_id, full_name) or (None, error_json)."""
    pool = get_pool()
    rows = await pool.fetch(
        "SELECT employee_id, first_name, last_name FROM employees "
        "WHERE (first_name || ' ' || last_name) ILIKE $1",
        f"%{name}%",
    )
    if not rows:
        return None, _j({"error": f"Employee '{name}' not found", "reason": "No employee in the database matches this name"})
    if len(rows) > 1:
        return None, _j({"error": f"Multiple employees match '{name}'", "matches": [f"{r['first_name']} {r['last_name']}" for r in rows]})
    r = rows[0]
    return r["employee_id"], f"{r['first_name']} {r['last_name']}"


# ── READ TOOLS ──────────────────────────────────────────────────────────────

async def list_employees(
    status: Optional[str] = None,
    department: Optional[str] = None,
    limit: int = 50,
) -> str:
    """List employees with optional filters. Returns name, status, department, position, email.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    conds = ["1=1"]
    args: list = []
    if status:
        args.append(status)
        conds.append(f"status = ${len(args)}")
    if department:
        args.append(f"%{department}%")
        conds.append(f"department ILIKE ${len(args)}")
    args.append(limit)
    rows = await pool.fetch(
        f"SELECT employee_id, first_name, last_name, status, department, position, email_work, email_personal "
        f"FROM employees WHERE {' AND '.join(conds)} LIMIT ${len(args)}",
        *args,
    )
    return _j([{
        "employee_id": str(r["employee_id"]),
        "name": f"{r['first_name']} {r['last_name']}",
        "link": f"/hr/employee/{r['employee_id']}",
        "status": r["status"],
        "department": r["department"],
        "position": r["position"],
        "email_work": r["email_work"],
        "email_personal": r["email_personal"],
    } for r in rows])


async def get_employee_detail(name: str) -> str:
    """Get detailed info about one employee by name (partial match). Includes contracts, contact info.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(name)
    if emp_id is None:
        return full_name  # error JSON

    row = await pool.fetchrow(
        "SELECT * FROM employees WHERE employee_id = $1", emp_id
    )
    contracts = await pool.fetch(
        "SELECT contract_type, employer, hourly_rate, monthly_rate, rate_currency, valid_from, valid_to "
        "FROM contracts WHERE employee_id = $1",
        emp_id,
    )
    return _j({
        "employee_id": str(emp_id),
        "name": full_name,
        "link": f"/hr/employee/{emp_id}",
        "status": row["status"],
        "department": row["department"],
        "position": row["position"],
        "seniority_level": row["seniority_level"],
        "work_location": row["work_location"],
        "email_work": row["email_work"],
        "email_personal": row["email_personal"],
        "phone_work": row["phone_work"],
        "phone_personal": row["phone_personal"],
        "discord_name": row["discord_name"],
        "hire_date": row["hire_date"],
        "end_date": row["end_date"],
        "birth_date": row["birth_date"],
        "nationality": row["nationality"],
        "bank_account": row["bank_account"],
        "iban": row["iban"],
        "ico": row["ico"],
        "health_insurer_code": row["health_insurer_code"],
        "contracts": [{
            "type": c["contract_type"],
            "employer": c["employer"],
            "hourly_rate": float(c["hourly_rate"]) if c["hourly_rate"] else None,
            "monthly_rate": float(c["monthly_rate"]) if c["monthly_rate"] else None,
            "currency": c["rate_currency"],
            "valid_from": c["valid_from"],
            "valid_to": c["valid_to"],
        } for c in contracts],
    })


async def get_employee_hours(name: str, year: Optional[int] = None, month: Optional[int] = None) -> str:
    """Get project hours for an employee in a given period. Shows hours per project per month.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(name)
    if emp_id is None:
        return full_name

    conds = ["employee_id = $1"]
    args: list = [emp_id]
    if year:
        args.append(year)
        conds.append(f"EXTRACT(YEAR FROM period_date) = ${len(args)}")

    rows = await pool.fetch(
        f"SELECT period_date, project_name, total_hours FROM employee_project_hours "
        f"WHERE {' AND '.join(conds)} ORDER BY period_date",
        *args,
    )

    monthly: dict[str, dict[str, float]] = {}
    total = 0.0
    for r in rows:
        if month and r["period_date"].month != month:
            continue
        m_key = f"{r['period_date'].year}-{r['period_date'].month:02d}"
        if m_key not in monthly:
            monthly[m_key] = {}
        monthly[m_key][r["project_name"]] = monthly[m_key].get(r["project_name"], 0) + float(r["total_hours"])
        total += float(r["total_hours"])

    return _j({
        "employee_id": str(emp_id),
        "employee": full_name,
        "link": f"/hr/employee/{emp_id}?tab=projekty",
        "months": {m: {p: round(h, 2) for p, h in projects.items()} for m, projects in sorted(monthly.items())},
        "total_hours": round(total, 2),
    })


async def get_project_summary(project: str, year: Optional[int] = None, month: Optional[int] = None) -> str:
    """Get total hours per employee for a project. Shows who works on it and how much.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    conds = ["ph.project_name ILIKE $1"]
    args: list = [f"%{project}%"]
    if year:
        args.append(year)
        conds.append(f"EXTRACT(YEAR FROM ph.period_date) = ${len(args)}")

    rows = await pool.fetch(
        f"SELECT e.first_name, e.last_name, ph.period_date, ph.total_hours "
        f"FROM employee_project_hours ph "
        f"JOIN employees e ON e.employee_id = ph.employee_id "
        f"WHERE {' AND '.join(conds)}",
        *args,
    )

    per_person: dict[str, float] = {}
    for r in rows:
        if month and r["period_date"].month != month:
            continue
        name_key = f"{r['first_name']} {r['last_name']}"
        per_person[name_key] = per_person.get(name_key, 0) + float(r["total_hours"])

    return _j({
        "project": project,
        "people": {n: round(h, 2) for n, h in sorted(per_person.items(), key=lambda x: -x[1])},
        "total_hours": round(sum(per_person.values()), 2),
    })


async def get_profitability(customer: Optional[str] = None, year: Optional[int] = None) -> str:
    """Get revenue, cost, profit, and margin per customer. Uses project mapping to match Toggl projects to customers.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()

    rev_conds = ["1=1"]
    rev_args: list = []
    if year:
        rev_args.append(year)
        rev_conds.append(f"period_year = ${len(rev_args)}")
    if customer:
        rev_args.append(f"%{customer}%")
        rev_conds.append(f"project_name ILIKE ${len(rev_args)}")

    rev_rows = await pool.fetch(
        f"SELECT project_name, SUM(amount) as total FROM project_revenues "
        f"WHERE {' AND '.join(rev_conds)} GROUP BY project_name",
        *rev_args,
    )
    revenue = {r["project_name"]: float(r["total"]) for r in rev_rows}

    mapping = await pool.fetch("SELECT toggl_project, revenue_label FROM project_mappings")
    proj_map = {m["toggl_project"]: m["revenue_label"] for m in mapping}

    ph_conds = ["1=1"]
    ph_args: list = []
    if year:
        ph_args.append(year)
        ph_conds.append(f"EXTRACT(YEAR FROM period_date) = ${len(ph_args)}")

    ph_rows = await pool.fetch(
        f"SELECT project_name, SUM(total_hours) as hours FROM employee_project_hours "
        f"WHERE {' AND '.join(ph_conds)} GROUP BY project_name",
        *ph_args,
    )

    cost_hours: dict[str, float] = {}
    for r in ph_rows:
        label = proj_map.get(r["project_name"])
        if not label or label.startswith("__"):
            continue
        if customer and customer.lower() not in label.lower():
            continue
        cost_hours[label] = cost_hours.get(label, 0) + float(r["hours"])

    all_labels = sorted(set(list(revenue.keys()) + list(cost_hours.keys())))
    return _j([{
        "customer": label,
        "revenue": round(revenue.get(label, 0), 0),
        "hours": round(cost_hours.get(label, 0), 1),
        "note": "Use Project Costs page for exact cost calculation with rates",
    } for label in all_labels])


async def get_payroll_summary(name: Optional[str] = None, year: Optional[int] = None, month: Optional[int] = None) -> str:
    """Get payroll records for an employee or all employees in a period.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    conds = ["1=1"]
    args: list = []
    if year:
        args.append(year)
        conds.append(f"pr.period_year = ${len(args)}")
    if month:
        args.append(month)
        conds.append(f"pr.period_month = ${len(args)}")
    if name:
        args.append(f"%{name}%")
        conds.append(f"(e.first_name || ' ' || e.last_name) ILIKE ${len(args)}")

    rows = await pool.fetch(
        f"SELECT e.employee_id, e.first_name, e.last_name, pr.period_year, pr.period_month, "
        f"pr.company, pr.contract_type, pr.gross_salary, pr.net_salary, pr.tax_deducted "
        f"FROM payroll_records pr JOIN employees e ON e.employee_id = pr.employee_id "
        f"WHERE {' AND '.join(conds)} LIMIT 100",
        *args,
    )
    return _j([{
        "employee_id": str(r["employee_id"]),
        "employee": f"{r['first_name']} {r['last_name']}",
        "link": f"/hr/employee/{r['employee_id']}?tab=mzdy",
        "period": f"{r['period_year']}-{r['period_month']:02d}",
        "company": r["company"],
        "contract_type": r["contract_type"],
        "gross": float(r["gross_salary"]),
        "net": float(r["net_salary"]),
        "tax": float(r["tax_deducted"]),
    } for r in rows])


async def get_contracts(name: Optional[str] = None, active_only: bool = True) -> str:
    """Get contract details (type, employer, rate, validity) for an employee or all employees.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    conds = ["1=1"]
    args: list = []
    if name:
        args.append(f"%{name}%")
        conds.append(f"(e.first_name || ' ' || e.last_name) ILIKE ${len(args)}")
    if active_only:
        conds.append("(c.valid_to IS NULL OR c.valid_to >= CURRENT_DATE)")

    rows = await pool.fetch(
        f"SELECT e.employee_id, e.first_name, e.last_name, c.contract_id, c.contract_type, c.employer, "
        f"c.hourly_rate, c.monthly_rate, c.rate_currency, c.valid_from, c.valid_to "
        f"FROM contracts c JOIN employees e ON e.employee_id = c.employee_id "
        f"WHERE {' AND '.join(conds)}",
        *args,
    )
    return _j([{
        "employee_id": str(r["employee_id"]),
        "employee": f"{r['first_name']} {r['last_name']}",
        "link": f"/hr/employee/{r['employee_id']}?tab=smlouvy",
        "contract_id": str(r["contract_id"]),
        "type": r["contract_type"],
        "employer": r["employer"],
        "hourly_rate": float(r["hourly_rate"]) if r["hourly_rate"] else None,
        "monthly_rate": float(r["monthly_rate"]) if r["monthly_rate"] else None,
        "currency": r["rate_currency"],
        "valid_from": r["valid_from"],
        "valid_to": r["valid_to"],
    } for r in rows])


async def get_team_overview() -> str:
    """Get overview of team: headcount by status, department breakdown, average rates.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    emp_rows = await pool.fetch("SELECT status, department FROM employees")
    contract_rows = await pool.fetch(
        "SELECT contract_type, hourly_rate FROM contracts "
        "WHERE contract_type IS NOT NULL AND employer IS NOT NULL "
        "AND (valid_to IS NULL OR valid_to >= CURRENT_DATE)"
    )

    by_status: dict[str, int] = {}
    by_dept: dict[str, int] = {}
    for r in emp_rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        if r["department"]:
            by_dept[r["department"]] = by_dept.get(r["department"], 0) + 1

    rates = [float(r["hourly_rate"]) for r in contract_rows if r["hourly_rate"]]
    return _j({
        "total_employees": len(emp_rows),
        "by_status": by_status,
        "by_department": by_dept,
        "active_contracts": len(contract_rows),
        "avg_hourly_rate": round(sum(rates) / len(rates), 0) if rates else 0,
    })


async def run_sql(query: str) -> str:
    """Run a read-only SQL query against the database. LAST RESORT — only for questions no other tool can handle.

    Tables: employees, contracts, payroll_records, employee_project_hours, project_revenues, project_mappings.
    Only SELECT queries allowed.

    ::policy::{"risk": "low"}
    """
    if not query.strip().upper().startswith("SELECT"):
        return _j({"error": "Only SELECT queries are allowed", "suggestion": "Use specialized write tools instead of SQL"})

    pool = get_pool()
    try:
        rows = await pool.fetch(query)
        if not rows:
            return _j({"columns": [], "rows": [], "count": 0})
        columns = list(rows[0].keys())
        return _j({
            "columns": columns,
            "rows": [dict(zip(columns, [r[c] for c in columns])) for r in rows[:100]],
            "count": len(rows),
        })
    except Exception as e:
        return _j({"error": str(e)})


async def get_dashboard_kpis() -> str:
    """Get key performance indicators: previous month revenue, cost, profit, active contracts, avg rate.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    today = date.today()
    prev_month = today.month - 1 if today.month > 1 else 12
    prev_year = today.year if today.month > 1 else today.year - 1

    emp_rows = await pool.fetch("SELECT status FROM employees")
    active = sum(1 for r in emp_rows if r["status"] in ("Employed", "Probation"))

    contract_rows = await pool.fetch(
        "SELECT contract_type, hourly_rate FROM contracts "
        "WHERE contract_type IS NOT NULL AND employer IS NOT NULL "
        "AND (valid_to IS NULL OR valid_to >= CURRENT_DATE)"
    )
    rates = [float(r["hourly_rate"]) for r in contract_rows if r["hourly_rate"]]

    prev_hours = await pool.fetchval(
        "SELECT COALESCE(SUM(total_hours), 0) FROM employee_project_hours "
        "WHERE EXTRACT(YEAR FROM period_date) = $1 AND EXTRACT(MONTH FROM period_date) = $2 "
        "AND project_name != 'No Project'",
        prev_year, prev_month,
    )

    prev_revenue = await pool.fetchval(
        "SELECT COALESCE(SUM(amount), 0) FROM project_revenues "
        "WHERE period_year = $1 AND period_month = $2",
        prev_year, prev_month,
    )

    return _j({
        "date": today.isoformat(),
        "previous_month": f"{prev_year}-{prev_month:02d}",
        "total_employees": len(emp_rows),
        "active_employees": active,
        "active_contracts": len(contract_rows),
        "avg_hourly_rate": round(sum(rates) / len(rates), 0) if rates else 0,
        "prev_month_hours": round(float(prev_hours), 1),
        "prev_month_revenue": round(float(prev_revenue), 0),
    })


async def get_recent_changes(name: Optional[str] = None, limit: int = 10) -> str:
    """Get recent write operations (audit log). Shows what changed, old/new values, when.

    ::policy::{"risk": "low"}
    """
    pool = get_pool()
    conds = ["1=1"]
    args: list = []
    if name:
        args.append(f"%{name}%")
        conds.append(f"entity_name ILIKE ${len(args)}")
    args.append(limit)

    rows = await pool.fetch(
        f"SELECT id, entity_id, entity_name, entity_type, action, field, old_value, new_value, undone, created_at "
        f"FROM audit_log WHERE {' AND '.join(conds)} ORDER BY created_at DESC LIMIT ${len(args)}",
        *args,
    )
    if not rows:
        return _j({"message": "No recent changes found"})

    return _j([{
        "id": str(r["id"]),
        "entity_id": r["entity_id"],
        "entity": r["entity_name"],
        "entity_type": r["entity_type"],
        "action": r["action"],
        "field": r["field"],
        "old_value": r["old_value"],
        "new_value": r["new_value"],
        "undone": r["undone"],
        "when": r["created_at"],
    } for r in rows])


# ── WRITE TOOLS ──────────────────────────────────────────────────────────────

ALLOWED_EMPLOYEE_FIELDS = {
    "first_name", "last_name", "title", "birth_date", "birth_number", "birth_place",
    "nationality", "gender", "email_work", "email_personal", "phone_work", "phone_personal",
    "discord_name", "emergency_contact_name", "emergency_contact_phone",
    "addr_street", "addr_city", "addr_zip", "work_addr_street", "work_addr_city", "work_addr_zip",
    "department", "position", "status", "hire_date", "end_date", "work_location", "seniority_level",
    "bank_account", "tax_residence", "ico", "epc", "iban", "swift", "health_insurer_code",
}
DATE_FIELDS_EMP = {"birth_date", "hire_date", "end_date", "health_insurer_valid_from"}


async def update_employee(name: str, field: str, value: str) -> str:
    """Update a field on an employee record. Only for manual data. Always confirm with the user before calling this.

    ::policy::{"risk": "medium"}
    """
    if field not in ALLOWED_EMPLOYEE_FIELDS:
        return _j({"error": f"Field '{field}' is not allowed", "allowed_fields": sorted(ALLOWED_EMPLOYEE_FIELDS)})

    pool = get_pool()
    rows = await pool.fetch(
        "SELECT employee_id, first_name, last_name FROM employees "
        "WHERE (first_name || ' ' || last_name) ILIKE $1",
        f"%{name}%",
    )
    if not rows:
        return _j({"error": f"Employee '{name}' not found"})
    if len(rows) > 1:
        return _j({"error": f"Multiple employees match '{name}'", "matches": [f"{r['first_name']} {r['last_name']}" for r in rows]})

    emp = rows[0]
    emp_id = emp["employee_id"]
    full_name = f"{emp['first_name']} {emp['last_name']}"

    parsed_value: object = value
    if field in DATE_FIELDS_EMP:
        if value and value != "null":
            try:
                parsed_value = _parse_date(value)
            except ValueError:
                return _j({"error": f"Invalid date format '{value}'", "suggestion": "Use YYYY-MM-DD"})
        else:
            parsed_value = None
    elif value in ("null", ""):
        parsed_value = None

    old_row = await pool.fetchrow(f"SELECT {field} FROM employees WHERE employee_id = $1", emp_id)
    old_value = old_row[field] if old_row else None

    await pool.execute(
        f"UPDATE employees SET {field} = $1 WHERE employee_id = $2",
        parsed_value, emp_id,
    )
    await pool.execute(
        "INSERT INTO audit_log (id, entity_type, entity_id, entity_name, field, old_value, new_value, action, source, undone) "
        "VALUES ($1, 'employee', $2, $3, $4, $5, $6, 'update', 'ai_agent', false)",
        str(uuid.uuid4()), emp_id, full_name, field,
        str(old_value) if old_value is not None else None,
        str(parsed_value) if parsed_value is not None else None,
    )

    return _j({"success": True, "employee_id": str(emp_id), "employee": full_name, "link": f"/hr/employee/{emp_id}", "field": field, "old_value": old_value, "new_value": parsed_value})


async def create_employee(
    first_name: str,
    last_name: str,
    email_work: Optional[str] = None,
    email_personal: Optional[str] = None,
    phone_personal: Optional[str] = None,
    department: Optional[str] = None,
    position: Optional[str] = None,
    hire_date: Optional[str] = None,
) -> str:
    """Create a new employee. Requires at minimum first_name and last_name.

    ::policy::{"risk": "medium"}
    """
    pool = get_pool()
    emp_id = str(uuid.uuid4())
    parsed_hire = _parse_date(hire_date) if hire_date else None

    await pool.execute(
        "INSERT INTO employees (employee_id, first_name, last_name, email_work, email_personal, "
        "phone_personal, department, position, hire_date, status) "
        "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'Probation')",
        emp_id, first_name, last_name, email_work, email_personal,
        phone_personal, department, position, parsed_hire,
    )
    return _j({"success": True, "employee_id": emp_id, "name": f"{first_name} {last_name}"})


async def create_contract(
    employee_name: str,
    contract_type: str,
    employer: str,
    hourly_rate: Optional[float] = None,
    monthly_rate: Optional[float] = None,
    rate_currency: str = "CZK",
    valid_from: Optional[str] = None,
    valid_to: Optional[str] = None,
    weekly_hours: float = 40,
    notice_period_days: int = 60,
    gdpr_consent: bool = True,
    parent_contract_id: Optional[str] = None,
) -> str:
    """Create a new contract for an employee. Always include employer. Confirm with user before calling.

    ::policy::{"risk": "medium"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(employee_name)
    if emp_id is None:
        return full_name

    if not employer:
        return _j({"error": "Missing 'employer' parameter", "suggestion": "Check the original contract for the employer name."})

    contract_id = str(uuid.uuid4())
    parsed_from = _parse_date(valid_from) if valid_from else None
    parsed_to = _parse_date(valid_to) if valid_to else None

    await pool.execute(
        "INSERT INTO contracts (contract_id, employee_id, contract_type, employer, hourly_rate, monthly_rate, "
        "rate_currency, valid_from, valid_to, weekly_hours, notice_period_days, gdpr_consent, parent_contract_id) "
        "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)",
        contract_id, emp_id, contract_type, employer, hourly_rate, monthly_rate,
        rate_currency, parsed_from, parsed_to, weekly_hours, notice_period_days, gdpr_consent,
        parent_contract_id,
    )
    await pool.execute(
        "INSERT INTO audit_log (id, entity_type, entity_id, entity_name, field, old_value, new_value, action, source, undone) "
        "VALUES ($1, 'contract', $2, $3, '*', NULL, $4, 'create', 'ai_agent', false)",
        str(uuid.uuid4()), contract_id, f"{full_name} — {contract_type} {employer}", f"{contract_type} {employer}",
    )

    return _j({"success": True, "employee_id": str(emp_id), "contract_id": contract_id, "employee": full_name, "link": f"/hr/employee/{emp_id}?tab=smlouvy", "type": contract_type, "employer": employer})


ALLOWED_CONTRACT_FIELDS = {
    "hourly_rate", "monthly_rate", "rate_currency", "valid_from", "valid_to",
    "weekly_hours", "notice_period_days", "signed_date", "employer", "contract_type",
    "remote_allowed", "non_compete_months", "probation_end_date",
}
CONTRACT_DATE_FIELDS = {"valid_from", "valid_to", "signed_date", "probation_end_date"}


async def update_contract(
    employee_name: str,
    contract_type: str,
    employer: str,
    field: str,
    value: str,
) -> str:
    """Update a field on an existing contract. Confirm with user before calling.

    ::policy::{"risk": "medium"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(employee_name)
    if emp_id is None:
        return full_name

    if field not in ALLOWED_CONTRACT_FIELDS:
        return _j({"error": f"Field '{field}' not allowed", "allowed_fields": sorted(ALLOWED_CONTRACT_FIELDS)})

    rows = await pool.fetch(
        "SELECT contract_id FROM contracts WHERE employee_id = $1 AND contract_type = $2 AND employer = $3 "
        "ORDER BY COALESCE(valid_from, '1900-01-01') DESC",
        emp_id, contract_type, employer,
    )
    if not rows:
        return _j({"error": f"No {contract_type} contract at {employer} found for {employee_name}"})

    contract_id = rows[0]["contract_id"]
    old_row = await pool.fetchrow(f"SELECT {field} FROM contracts WHERE contract_id = $1", contract_id)
    old_value = old_row[field] if old_row else None

    parsed_value: object = value
    if field in CONTRACT_DATE_FIELDS:
        parsed_value = _parse_date(value) if value and value != "null" else None
    elif field in ("hourly_rate", "monthly_rate", "weekly_hours"):
        parsed_value = float(value) if value else None
    elif field in ("notice_period_days", "non_compete_months"):
        parsed_value = int(value) if value else None
    elif field == "remote_allowed":
        parsed_value = value.lower() in ("true", "1", "yes") if isinstance(value, str) else bool(value)

    await pool.execute(f"UPDATE contracts SET {field} = $1 WHERE contract_id = $2", parsed_value, contract_id)
    await pool.execute(
        "INSERT INTO audit_log (id, entity_type, entity_id, entity_name, field, old_value, new_value, action, source, undone) "
        "VALUES ($1, 'contract', $2, $3, $4, $5, $6, 'update', 'ai_agent', false)",
        str(uuid.uuid4()), contract_id, f"{full_name} — {contract_type} {employer}", field,
        str(old_value) if old_value is not None else None,
        str(parsed_value) if parsed_value is not None else None,
    )

    return _j({"success": True, "employee_id": str(emp_id), "contract_id": str(contract_id), "employee": full_name, "link": f"/hr/employee/{emp_id}?tab=smlouvy", "contract": f"{contract_type} {employer}", "field": field, "old_value": old_value, "new_value": parsed_value})


async def delete_contract(employee_name: str, contract_type: str, employer: str) -> str:
    """Delete a contract for an employee. Use get_contracts first to identify the exact contract. Confirm before calling.

    ::policy::{"risk": "high"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(employee_name)
    if emp_id is None:
        return full_name

    rows = await pool.fetch(
        "SELECT contract_id, hourly_rate, monthly_rate FROM contracts "
        "WHERE employee_id = $1 AND contract_type = $2 AND employer = $3 "
        "ORDER BY COALESCE(valid_from, '1900-01-01') DESC",
        emp_id, contract_type, employer,
    )
    if not rows:
        return _j({"error": f"No {contract_type} contract at {employer} found for {employee_name}"})

    contract_id = str(rows[0]["contract_id"])
    rate = rows[0]["hourly_rate"] or rows[0]["monthly_rate"]

    await pool.execute("DELETE FROM amendments WHERE contract_id = $1", contract_id)
    await pool.execute("DELETE FROM contracts WHERE contract_id = $1", contract_id)
    await pool.execute(
        "INSERT INTO audit_log (id, entity_type, entity_id, entity_name, field, old_value, new_value, action, source, undone) "
        "VALUES ($1, 'contract', $2, $3, '*', $4, NULL, 'delete', 'ai_agent', false)",
        str(uuid.uuid4()), contract_id, f"{full_name} — {contract_type} {employer}",
        f"{contract_type} {employer} rate={rate}",
    )

    return _j({"success": True, "employee_id": str(emp_id), "employee": full_name, "link": f"/hr/employee/{emp_id}?tab=smlouvy", "deleted": f"{contract_type} {employer}"})


async def undo_change(audit_id: str) -> str:
    """Undo a specific change by its audit log ID. Show the change details and confirm before calling.

    ::policy::{"risk": "medium"}
    """
    pool = get_pool()
    log = await pool.fetchrow("SELECT * FROM audit_log WHERE id = $1", audit_id)
    if not log:
        return _j({"error": f"Audit log entry '{audit_id}' not found"})
    if log["undone"]:
        return _j({"error": "This change was already undone"})
    if log["action"] in ("delete", "create"):
        return _j({"error": f"Cannot undo a {log['action']} operation via this tool"})

    old_val: object = log["old_value"]

    if log["entity_type"] == "employee":
        if log["field"] in DATE_FIELDS_EMP:
            old_val = _parse_date(log["old_value"]) if log["old_value"] else None
        await pool.execute(
            f"UPDATE employees SET {log['field']} = $1 WHERE employee_id = $2",
            old_val, log["entity_id"],
        )
    elif log["entity_type"] == "contract":
        if log["field"] in CONTRACT_DATE_FIELDS:
            old_val = _parse_date(log["old_value"]) if log["old_value"] else None
        elif log["field"] in ("hourly_rate", "monthly_rate", "weekly_hours"):
            old_val = float(log["old_value"]) if log["old_value"] else None
        elif log["field"] == "notice_period_days":
            old_val = int(log["old_value"]) if log["old_value"] else None
        await pool.execute(
            f"UPDATE contracts SET {log['field']} = $1 WHERE contract_id = $2",
            old_val, log["entity_id"],
        )
    else:
        return _j({"error": f"Undo not supported for entity type '{log['entity_type']}'"})

    await pool.execute("UPDATE audit_log SET undone = TRUE WHERE id = $1", audit_id)

    return _j({"success": True, "undone": audit_id, "entity": log["entity_name"], "field": log["field"], "restored_value": log["old_value"]})


async def generate_contract_document(
    employee_name: str,
    contract_type: Optional[str] = None,
    employer: Optional[str] = None,
    doc_type: str = "contract",
) -> str:
    """Generate a contract document (PDF) from a markdown template. Variables are auto-substituted.

    The generated PDF is stored and linked to the contract. Confirm with user before calling.

    ::policy::{"risk": "medium"}
    """
    pool = get_pool()
    emp_id, full_name = await _resolve_employee(employee_name)
    if emp_id is None:
        return full_name

    # Find the contract to get its ID for the API call
    conds = ["employee_id = $1"]
    args: list = [emp_id]
    if contract_type:
        args.append(contract_type)
        conds.append(f"contract_type = ${len(args)}")
    if employer:
        args.append(employer)
        conds.append(f"employer = ${len(args)}")

    rows = await pool.fetch(
        f"SELECT contract_id FROM contracts WHERE {' AND '.join(conds)} "
        f"ORDER BY COALESCE(valid_from, '1900-01-01') DESC LIMIT 1",
        *args,
    )
    if not rows:
        return _j({"error": f"No contract found for {full_name}"})

    contract_id = str(rows[0]["contract_id"])

    # Delegate to HR backend HTTP API — document generation requires internal
    # template rendering and PDF libraries that live in the backend.
    hr_url = os.environ.get("HR_BACKEND_URL", "http://localhost:8000")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{hr_url}/hr/employees/{emp_id}/contracts/{contract_id}/generate-document",
                json={"doc_type": doc_type},
            )
            if resp.status_code == 200:
                data = resp.json()
                return _j({
                    "success": True,
                    "document": data.get("template_name"),
                    "doc_type": doc_type,
                    "employee": full_name,
                    "link": f"/hr/employee/{emp_id}?tab=smlouvy",
                })
            return _j({"error": f"Backend returned {resp.status_code}: {resp.text[:200]}"})
    except httpx.RequestError as e:
        return _j({"error": f"Cannot reach HR backend: {e}", "suggestion": f"Ensure HR backend is running at {hr_url}"})


# ── WORKFLOW TOOLS ───────────────────────────────────────────────────────────

async def list_workflows() -> str:
    """Return all active workflow definitions: name and a one-line preview of instructions."""
    pool = get_pool()
    rows = await pool.fetch(
        "SELECT name, body FROM workflows WHERE is_active = TRUE ORDER BY name"
    )
    if not rows:
        return _j({
            "workflows": [],
            "message": "No workflows defined. Create step-by-step workflow instructions in Settings → Workflows.",
        })
    return _j([{
        "name": r["name"],
        "preview": (r["body"] or "")[:150].strip() + ("…" if len(r["body"] or "") > 150 else ""),
    } for r in rows])


async def get_workflow_instructions(name: str) -> str:
    """Return the full step-by-step instructions for a named workflow (partial name match)."""
    pool = get_pool()
    rows = await pool.fetch(
        "SELECT name, body FROM workflows WHERE is_active = TRUE AND name ILIKE $1 ORDER BY name LIMIT 1",
        f"%{name}%",
    )
    if not rows:
        available = await pool.fetch(
            "SELECT name FROM workflows WHERE is_active = TRUE ORDER BY name"
        )
        return _j({
            "error": f"Workflow '{name}' not found",
            "available": [r["name"] for r in available],
            "suggestion": "Call list_workflows to see all available workflows, then use the exact name.",
        })
    r = rows[0]
    return _j({"name": r["name"], "instructions": r["body"]})
