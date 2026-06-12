"""MCP server for Workforce HUB HR module.

Exposes 18 tools to the orchestrator agent. Run with:
    uv run python main.py
or:
    uvicorn main:app --port 8001

Environment variables:
    DATABASE_URL     asyncpg-compatible postgres URL (required)
    HR_BACKEND_URL   HR backend base URL for generate_contract_document (default: http://localhost:8000)
    PORT             HTTP port to listen on (default: 8001)
"""

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastmcp import FastMCP

import database
import tools as t

load_dotenv()

mcp = FastMCP("hr-assistant")


# ── Tool registrations ────────────────────────────────────────────────────────

@mcp.tool()
async def list_employees(status: str = "", department: str = "", limit: int = 50) -> str:
    """List employees with optional filters. Returns name, status, department, position, email.

    ::policy::{"risk": "low"}
    """
    return await t.list_employees(
        status=status or None,
        department=department or None,
        limit=limit,
    )


@mcp.tool()
async def get_employee_detail(name: str) -> str:
    """Get detailed info about one employee by name (partial match). Includes contracts, contact info.

    ::policy::{"risk": "low"}
    """
    return await t.get_employee_detail(name)


@mcp.tool()
async def get_employee_hours(name: str, year: int = 0, month: int = 0) -> str:
    """Get project hours for an employee in a given period. Shows hours per project per month.

    ::policy::{"risk": "low"}
    """
    return await t.get_employee_hours(name, year=year or None, month=month or None)


@mcp.tool()
async def get_project_summary(project: str, year: int = 0, month: int = 0) -> str:
    """Get total hours per employee for a project.

    ::policy::{"risk": "low"}
    """
    return await t.get_project_summary(project, year=year or None, month=month or None)


@mcp.tool()
async def get_profitability(customer: str = "", year: int = 0) -> str:
    """Get revenue, cost, profit, and margin per customer. Uses project mapping.

    ::policy::{"risk": "low"}
    """
    return await t.get_profitability(customer=customer or None, year=year or None)


@mcp.tool()
async def get_payroll_summary(name: str = "", year: int = 0, month: int = 0) -> str:
    """Get payroll records for an employee or all employees in a period.

    ::policy::{"risk": "low"}
    """
    return await t.get_payroll_summary(name=name or None, year=year or None, month=month or None)


@mcp.tool()
async def get_contracts(name: str = "", active_only: bool = True) -> str:
    """Get contract details (type, employer, rate, validity) for an employee or all employees.

    ::policy::{"risk": "low"}
    """
    return await t.get_contracts(name=name or None, active_only=active_only)


@mcp.tool()
async def get_team_overview() -> str:
    """Get overview of team: headcount by status, department breakdown, average rates.

    ::policy::{"risk": "low"}
    """
    return await t.get_team_overview()


@mcp.tool()
async def run_sql(query: str) -> str:
    """Run a read-only SQL SELECT query. LAST RESORT — use only when no other tool can answer.

    Tables: employees, contracts, payroll_records, employee_project_hours, project_revenues, project_mappings.

    ::policy::{"risk": "low"}
    """
    return await t.run_sql(query)


@mcp.tool()
async def get_dashboard_kpis() -> str:
    """Get key performance indicators: previous month revenue, active contracts, avg rate, headcount.

    ::policy::{"risk": "low"}
    """
    return await t.get_dashboard_kpis()


@mcp.tool()
async def get_recent_changes(name: str = "", limit: int = 10) -> str:
    """Get recent write operations (audit log). Use when user asks about changes or wants to undo.

    ::policy::{"risk": "low"}
    """
    return await t.get_recent_changes(name=name or None, limit=limit)


@mcp.tool()
async def update_employee(name: str, field: str, value: str) -> str:
    """Update a single field on an employee record. Confirm with user before calling.

    Allowed fields: first_name, last_name, email_work, email_personal, phone_work, phone_personal,
    department, position, status, hire_date, discord_name, bank_account, iban, ico, and more.

    ::policy::{"risk": "medium"}
    """
    return await t.update_employee(name, field, value)


@mcp.tool()
async def create_employee(
    first_name: str,
    last_name: str,
    email_work: str = "",
    email_personal: str = "",
    phone_personal: str = "",
    department: str = "",
    position: str = "",
    hire_date: str = "",
) -> str:
    """Create a new employee. Confirm with user before calling.

    ::policy::{"risk": "medium"}
    """
    return await t.create_employee(
        first_name, last_name,
        email_work=email_work or None,
        email_personal=email_personal or None,
        phone_personal=phone_personal or None,
        department=department or None,
        position=position or None,
        hire_date=hire_date or None,
    )


@mcp.tool()
async def create_contract(
    employee_name: str,
    contract_type: str,
    employer: str,
    hourly_rate: float = 0,
    monthly_rate: float = 0,
    rate_currency: str = "CZK",
    valid_from: str = "",
    valid_to: str = "",
    weekly_hours: float = 40,
    notice_period_days: int = 60,
    parent_contract_id: str = "",
) -> str:
    """Create a new contract for an employee. Always include employer. Confirm before calling.

    contract_type: B2B | DPP | HPP | DPČ
    employer: company short name from Settings → Companies (e.g. Wingsdata, BitSwan, LibertyAces)

    ::policy::{"risk": "medium"}
    """
    return await t.create_contract(
        employee_name, contract_type, employer,
        hourly_rate=hourly_rate or None,
        monthly_rate=monthly_rate or None,
        rate_currency=rate_currency,
        valid_from=valid_from or None,
        valid_to=valid_to or None,
        weekly_hours=weekly_hours,
        notice_period_days=notice_period_days,
        parent_contract_id=parent_contract_id or None,
    )


@mcp.tool()
async def update_contract(
    employee_name: str,
    contract_type: str,
    employer: str,
    field: str,
    value: str,
) -> str:
    """Update a field on an existing contract. Confirm before calling.

    ::policy::{"risk": "medium"}
    """
    return await t.update_contract(employee_name, contract_type, employer, field, value)


@mcp.tool()
async def delete_contract(employee_name: str, contract_type: str, employer: str) -> str:
    """Delete a contract. Use get_contracts first to identify the exact one. Confirm before calling.

    ::policy::{"risk": "high"}
    """
    return await t.delete_contract(employee_name, contract_type, employer)


@mcp.tool()
async def undo_change(audit_id: str) -> str:
    """Undo a specific change by its audit log ID. Show details and confirm before calling.

    ::policy::{"risk": "medium"}
    """
    return await t.undo_change(audit_id)


@mcp.tool()
async def generate_contract_document(
    employee_name: str,
    contract_type: str = "",
    employer: str = "",
    doc_type: str = "contract",
) -> str:
    """Generate a contract document (PDF) from a markdown template. Confirm before calling.

    doc_type: 'contract' | 'amendment' | 'termination'

    Delegates PDF rendering to the HR backend service.

    ::policy::{"risk": "medium"}
    """
    return await t.generate_contract_document(
        employee_name,
        contract_type=contract_type or None,
        employer=employer or None,
        doc_type=doc_type,
    )


@mcp.tool()
async def list_workflows() -> str:
    """List all active workflow definitions. Returns name and a one-line preview for each.

    Call this when the user asks to perform a multi-step operation (monthly report, onboarding,
    contract renewal, etc.) to check whether a predefined workflow exists for it.

    ::policy::{"risk": "low"}
    """
    return await t.list_workflows()


@mcp.tool()
async def get_workflow_instructions(name: str) -> str:
    """Get the full step-by-step instructions for a named workflow.

    name: workflow name or partial match (e.g. "monthly" matches "Monthly Report")

    After retrieving instructions, execute the steps in order. Ask the user for any
    missing information before starting.

    ::policy::{"risk": "low"}
    """
    return await t.get_workflow_instructions(name)


# ── Startup / shutdown ────────────────────────────────────────────────────────

async def _startup() -> None:
    await database.init_pool()


async def _shutdown() -> None:
    await database.close_pool()


if __name__ == "__main__":
    import asyncio

    async def _run():
        await _startup()
        port = int(os.environ.get("PORT", "8001"))
        await mcp.run_async(transport="streamable-http", host="0.0.0.0", port=port)
        await _shutdown()

    asyncio.run(_run())
