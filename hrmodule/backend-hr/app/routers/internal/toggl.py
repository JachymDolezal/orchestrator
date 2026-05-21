"""Toggl Track integration endpoints.

Workspace is hardcoded to "Time Management" (id 9017438).
"""

import asyncio
import csv
import io
from datetime import date

from fastapi import Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session
from app.models.employee import Employee
from app.models.contract import Contract
from app.models.payroll import PayrollRecord
from app.models.project_hours import EmployeeProjectHours
from app.models.toggl_raw import TogglRawEntry
from app.routers.internal import router
from app import toggl
from app.tasks import create_task, get_task, Task

async def _get_employer_to_client(db) -> dict[str, str]:
    """Load employer name → short_code mapping from companies table."""
    from app.models.company import Company
    result = await db.execute(
        __import__('sqlalchemy').select(Company).where(Company.is_active == True)
    )
    return {c.name: c.short_code for c in result.scalars().all() if c.short_code}


# ── Pydantic schemas ──


class CompanyHours(BaseModel):
    company: str
    dpp: bool
    total_seconds: int
    total_hours: float
    entries_count: int


class TimeEntrySummary(BaseModel):
    user_id: int
    name: str | None = None
    email: str | None = None
    total_seconds: int
    total_hours: float
    entries_count: int
    by_company: list[CompanyHours]


class SyncResult(BaseModel):
    workspace_name: str
    period_start: date
    period_end: date
    members: list[TimeEntrySummary]
    total_hours: float
    quota_remaining: int | None = None
    quota_resets_in: int | None = None


class ProjectHours(BaseModel):
    project_name: str
    total_seconds: int
    total_hours: float


class ProjectMemberSummary(BaseModel):
    user_id: int
    name: str | None = None
    email: str | None = None
    total_seconds: int
    total_hours: float
    by_project: list[ProjectHours]


class ProjectsResult(BaseModel):
    workspace_name: str
    period_start: date
    period_end: date
    members: list[ProjectMemberSummary]
    projects: list[str]
    total_hours: float
    saved_count: int = 0
    quota_remaining: int | None = None
    quota_resets_in: int | None = None


class PayrollLine(BaseModel):
    employee_id: str
    employee_name: str
    contract_type: str  # "B2B" or "DPP"
    employer: str  # "Wingsdata" / "LibertyAces"
    company: str  # "WD" / "LA"
    hourly_rate: float | None = None
    hours: float
    amount: float | None = None  # rate * hours, or None if no rate
    currency: str = "CZK"


class CalculatePayrollsResult(BaseModel):
    workspace_name: str
    period_year: int
    period_month: int
    lines: list[PayrollLine]
    saved_count: int = 0
    quota_remaining: int | None = None
    quota_resets_in: int | None = None


# ── Endpoints ──


@router.post("/hr/toggl/sync")
async def sync_time_entries(
    year: int = Query(..., description="Start year"),
    month: int = Query(..., ge=1, le=12, description="Start month (1-12)"),
    year_to: int | None = Query(None, description="End year"),
    month_to: int | None = Query(None, description="End month"),
):
    """Launch background task to sync time entries from Toggl."""
    task = create_task()
    asyncio.create_task(_run_sync_timesheets(task, year, month, year_to, month_to))
    return {"task_id": task.task_id}


# Store last sync result and raw data so frontend can fetch it / calculate-payrolls can reuse
_last_sync_result: dict[str, SyncResult] = {}
_sync_cache: dict[str, dict] = {}  # task_id → {rows, member_map, project_client, dpp_tag_ids}


@router.get("/hr/toggl/sync-result/{task_id}")
async def get_sync_result(task_id: str):
    result = _last_sync_result.get(task_id)
    if not result:
        raise HTTPException(status_code=404, detail="Result not found")
    return result


async def _run_sync_timesheets(task: Task, year: int, month: int, year_to: int | None, month_to: int | None):
    """Background worker: fetch time entries from Toggl."""
    try:
        y2 = year_to or year
        m2 = month_to or month
        from calendar import monthrange
        period_start = date(year, month, 1)
        last_day = monthrange(y2, m2)[1]
        period_end = date(y2, m2, last_day)

        task.log(f"Period: {period_start} → {period_end}")

        task.log("Fetching workspace members...")
        try:
            members = await toggl.get_workspace_members()
        except Exception as e:
            task.error(f"Failed to fetch members: {e}")
            task.finish("error")
            return

        member_map: dict[int, dict] = {}
        for m in members:
            member_map[m.get("uid", 0)] = {"name": m.get("name"), "email": m.get("email")}
        task.log(f"Found {len(members)} members")

        task.log("Fetching projects...")
        try:
            projects = await toggl.get_workspace_projects()
        except Exception:
            projects = []

        project_client: dict[int, str] = {}
        for p in projects:
            client = p.get("client_name") or "Other"
            project_client[p["id"]] = client
        task.log(f"Found {len(projects)} projects")

        task.log("Fetching tags...")
        try:
            tags = await toggl.get_workspace_tags()
        except Exception:
            tags = []

        dpp_tag_ids = {t["id"] for t in tags if t.get("name", "").upper() == "DPP"}
        task.log(f"Found {len(tags)} tags ({len(dpp_tag_ids)} DPP)")

        task.log("Fetching time entries from Toggl API...")
        try:
            rows = await toggl.get_time_entries(period_start, period_end)
        except Exception as e:
            task.error(f"Failed to fetch time entries: {e}")
            task.finish("error")
            return

        task.log(f"Received {len(rows)} time entry rows")

        # Aggregate per user → (company, dpp) for display table
        # AND per (email, year, month, company, dpp) for DB storage
        from datetime import datetime as dt
        from sqlalchemy import delete as sa_delete

        user_totals: dict[int, dict] = {}
        # monthly_raw: (email, year, month, company, dpp) → {name, total_seconds}
        monthly_raw: dict[tuple[str, int, int, str, bool], dict] = {}

        for row in rows:
            uid = row.get("user_id", 0)
            project_id = row.get("project_id")
            company = project_client.get(project_id, "Other") if project_id else "Other"
            is_dpp = bool(dpp_tag_ids & set(row.get("tag_ids", [])))
            info = member_map.get(uid, {})
            email = info.get("email", "")
            name = row.get("username") or info.get("name", "")

            for te in row.get("time_entries", []):
                seconds = te.get("seconds", 0)
                if seconds <= 0:
                    continue

                # User totals for display
                if uid not in user_totals:
                    user_totals[uid] = {
                        "user_id": uid, "name": name, "email": email,
                        "total_seconds": 0, "entries_count": 0, "buckets": {},
                    }
                user_totals[uid]["total_seconds"] += seconds
                user_totals[uid]["entries_count"] += 1
                bkey = (company, is_dpp)
                if bkey not in user_totals[uid]["buckets"]:
                    user_totals[uid]["buckets"][bkey] = {"total_seconds": 0, "entries_count": 0}
                user_totals[uid]["buckets"][bkey]["total_seconds"] += seconds
                user_totals[uid]["buckets"][bkey]["entries_count"] += 1

                # Monthly raw for DB
                if email:
                    start_str = te.get("start", "")
                    if start_str:
                        start_dt = dt.fromisoformat(start_str.replace("Z", "+00:00"))
                        mkey = (email.lower(), start_dt.year, start_dt.month, company, is_dpp)
                        if mkey not in monthly_raw:
                            monthly_raw[mkey] = {"name": name, "total_seconds": 0}
                        monthly_raw[mkey]["total_seconds"] += seconds

        # Save raw entries to DB
        task.log("Saving raw entries to DB...")
        async with async_session() as db:
            # Delete existing entries for the period months
            months_to_clear: set[tuple[int, int]] = set()
            for (_, y, m, _, _) in monthly_raw:
                months_to_clear.add((y, m))
            for y, m in months_to_clear:
                await db.execute(sa_delete(TogglRawEntry).where(
                    TogglRawEntry.period_year == y, TogglRawEntry.period_month == m))

            raw_count = 0
            for (email, y, m, company, is_dpp), data in monthly_raw.items():
                secs = data["total_seconds"]
                if secs <= 0:
                    continue
                db.add(TogglRawEntry(
                    email=email, name=data["name"],
                    period_year=y, period_month=m,
                    company=company, dpp=is_dpp,
                    total_seconds=secs, total_hours=round(secs / 3600, 2),
                ))
                raw_count += 1
            await db.commit()
            task.log(f"Saved {raw_count} raw entries to DB")

        # Build display result
        summaries = []
        grand_total = 0.0
        for data in user_totals.values():
            hours = round(data["total_seconds"] / 3600, 2)
            grand_total += hours
            by_company = [
                CompanyHours(
                    company=comp, dpp=is_dpp,
                    total_seconds=vals["total_seconds"],
                    total_hours=round(vals["total_seconds"] / 3600, 2),
                    entries_count=vals["entries_count"],
                )
                for (comp, is_dpp), vals in sorted(data["buckets"].items())
            ]
            summaries.append(TimeEntrySummary(
                user_id=data["user_id"], name=data["name"], email=data["email"],
                total_seconds=data["total_seconds"], total_hours=hours,
                entries_count=data["entries_count"], by_company=by_company,
            ))
        summaries.sort(key=lambda s: s.total_hours, reverse=True)

        result = SyncResult(
            workspace_name=toggl.WORKSPACE_NAME,
            period_start=period_start, period_end=period_end,
            members=summaries, total_hours=round(grand_total, 2),
            quota_remaining=toggl.quota_remaining, quota_resets_in=toggl.quota_resets_in,
        )
        _last_sync_result[task.task_id] = result

        task.log(f"Aggregated: {len(user_totals)} users, {round(grand_total, 1)}h total")
        task.log("Done!")
        task.finish("done")

    except Exception as e:
        task.error(f"Unexpected error: {e}")
        task.finish("error")


@router.get("/hr/toggl/task/{task_id}")
async def get_task_status(task_id: str, after: int = Query(0)):
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    logs = [{"level": l.level, "message": l.message, "ts": l.ts} for l in task.logs[after:]]
    return {"status": task.status, "logs": logs, "log_count": len(task.logs)}


@router.get("/hr/toggl/export-projects-csv")
async def export_projects_csv(db: AsyncSession = Depends(get_db)):
    """Export employee_project_hours from DB as CSV."""
    result = await db.execute(
        select(EmployeeProjectHours)
        .order_by(EmployeeProjectHours.period_year, EmployeeProjectHours.period_week)
    )
    records = result.scalars().all()

    emp_result = await db.execute(select(Employee))
    emp_names = {e.employee_id: e for e in emp_result.scalars().all()}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["employee_name", "email", "period_year", "period_week", "project_name", "total_hours"])

    for r in records:
        emp = emp_names.get(r.employee_id)
        name = f"{emp.first_name} {emp.last_name}" if emp else r.employee_id
        email = (emp.email_work or emp.email_personal or "") if emp else ""
        writer.writerow([name, email, r.period_year, r.period_week, r.project_name, float(r.total_hours)])

    output.seek(0)
    return StreamingResponse(output, media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=toggl_projects.csv"})


@router.post("/hr/toggl/import-projects-csv")
async def import_projects_csv(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    """Import project hours CSV directly into DB."""
    from sqlalchemy import delete as sa_delete
    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))

    # Build email → employee lookup
    emp_result = await db.execute(select(Employee))
    email_to_emp: dict[str, Employee] = {}
    for e in emp_result.scalars().all():
        if e.email_work:
            email_to_emp[e.email_work.lower()] = e
        if e.email_personal:
            k = e.email_personal.lower()
            if k not in email_to_emp:
                email_to_emp[k] = e

    weeks_seen: set[tuple[int, int]] = set()
    rows_to_add = []
    for r in reader:
        email = r.get("email", "").strip().lower()
        emp = email_to_emp.get(email)
        if not emp:
            continue
        iy = int(r["period_year"])
        iw = int(r["period_week"])
        weeks_seen.add((iy, iw))
        rows_to_add.append((emp.employee_id, iy, iw, r["project_name"], float(r["total_hours"])))

    # Delete existing weeks
    for iy, iw in weeks_seen:
        await db.execute(sa_delete(EmployeeProjectHours).where(
            EmployeeProjectHours.period_year == iy, EmployeeProjectHours.period_week == iw))

    for eid, iy, iw, proj, hours in rows_to_add:
        if hours > 0:
            db.add(EmployeeProjectHours(employee_id=eid, period_year=iy, period_week=iw,
                                         project_name=proj, total_hours=round(hours, 2)))
    await db.commit()

    # Approximate month range from ISO weeks
    if weeks_seen:
        from datetime import date as date_cls, timedelta
        min_yw = min(weeks_seen)
        max_yw = max(weeks_seen)
        jan4_min = date_cls(min_yw[0], 1, 4)
        start_d = jan4_min - timedelta(days=jan4_min.weekday()) + timedelta(weeks=min_yw[1] - 1)
        jan4_max = date_cls(max_yw[0], 1, 4)
        end_d = jan4_max - timedelta(days=jan4_max.weekday()) + timedelta(weeks=max_yw[1] - 1)
        return {"imported": len(rows_to_add), "year_from": start_d.year, "month_from": start_d.month, "year_to": end_d.year, "month_to": end_d.month}

    return {"imported": len(rows_to_add)}


@router.get("/hr/toggl/export-timesheets-csv/{task_id}")
async def export_timesheets_csv(task_id: str, db: AsyncSession = Depends(get_db)):
    """Export timesheets from DB (toggl_raw_entries) as CSV."""
    from app.models.toggl_raw import TogglRawEntry

    result = await db.execute(
        select(TogglRawEntry).order_by(TogglRawEntry.period_year, TogglRawEntry.period_month, TogglRawEntry.name)
    )
    records = result.scalars().all()

    if not records:
        raise HTTPException(status_code=404, detail="No timesheet data in DB. Run Fetch from Toggl and sync first.")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "email", "period_year", "period_month", "company", "dpp", "total_seconds", "total_hours"])

    for r in records:
        writer.writerow([r.name, r.email, r.period_year, r.period_month, r.company, r.dpp, r.total_seconds, float(r.total_hours)])

    output.seek(0)
    return StreamingResponse(output, media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=toggl_timesheets.csv"})


@router.post("/hr/toggl/import-timesheets-csv")
async def import_timesheets_csv(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    """Import timesheets CSV into toggl_raw_entries DB table."""
    from datetime import datetime as dt
    from sqlalchemy import delete as sa_delete

    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))

    # Aggregate: (email, year, month, company, dpp) → {name, total_seconds}
    monthly_raw: dict[tuple[str, int, int, str, bool], dict] = {}

    for r in reader:
        name = r.get("name", "")
        email = r.get("email", "").strip().lower()
        company = r.get("company", "Other")
        is_dpp = r.get("dpp", "False").lower() in ("true", "1")
        start = r.get("start", "")
        seconds = int(r.get("seconds", 0))

        if not email or seconds <= 0:
            continue

        # Determine month from start timestamp
        if start:
            start_dt = dt.fromisoformat(start.replace("Z", "+00:00"))
            y, m = start_dt.year, start_dt.month
        else:
            continue

        mkey = (email, y, m, company, is_dpp)
        if mkey not in monthly_raw:
            monthly_raw[mkey] = {"name": name, "total_seconds": 0}
        monthly_raw[mkey]["total_seconds"] += seconds

    # Save to DB
    months_to_clear: set[tuple[int, int]] = set()
    for (_, y, m, _, _) in monthly_raw:
        months_to_clear.add((y, m))
    for y, m in months_to_clear:
        await db.execute(sa_delete(TogglRawEntry).where(
            TogglRawEntry.period_year == y, TogglRawEntry.period_month == m))

    count = 0
    for (email, y, m, company, is_dpp), data in monthly_raw.items():
        secs = data["total_seconds"]
        if secs <= 0:
            continue
        db.add(TogglRawEntry(
            email=email, name=data["name"],
            period_year=y, period_month=m,
            company=company, dpp=is_dpp,
            total_seconds=secs, total_hours=round(secs / 3600, 2),
        ))
        count += 1
    await db.commit()

    # Return period range
    if months_to_clear:
        min_ym = min(months_to_clear)
        max_ym = max(months_to_clear)
    else:
        min_ym = max_ym = (0, 0)

    return {"imported": count, "year_from": min_ym[0], "month_from": min_ym[1], "year_to": max_ym[0], "month_to": max_ym[1]}


@router.post("/hr/toggl/projects")
async def sync_projects(
    year: int = Query(..., description="Start year"),
    month: int = Query(..., ge=1, le=12, description="Start month (1-12)"),
    year_to: int | None = Query(None, description="End year (defaults to start year)"),
    month_to: int | None = Query(None, description="End month (defaults to start month)"),
    save: bool = Query(False, description="If true, save project hours to DB"),
):
    """Launch background task to fetch project hours from Toggl."""
    task = create_task()
    asyncio.create_task(_run_sync_projects(task, year, month, year_to, month_to, save))
    return {"task_id": task.task_id}


async def _run_sync_projects(task: Task, year: int, month: int, year_to: int | None, month_to: int | None, save: bool):
    """Background worker: fetch Toggl data and optionally save to DB."""
    try:
        y2 = year_to or year
        m2 = month_to or month
        from calendar import monthrange
        period_start = date(year, month, 1)
        last_day = monthrange(y2, m2)[1]
        period_end = date(y2, m2, last_day)

        task.log(f"Period: {period_start} → {period_end}")

        task.log("Fetching workspace members...")
        try:
            members = await toggl.get_workspace_members()
        except Exception as e:
            task.error(f"Failed to fetch members: {e}")
            task.finish("error")
            return

        member_map: dict[int, dict] = {}
        for m in members:
            member_map[m.get("uid", 0)] = {"name": m.get("name"), "email": m.get("email")}
        task.log(f"Found {len(members)} members")

        task.log("Fetching projects...")
        try:
            projects = await toggl.get_workspace_projects()
        except Exception:
            projects = []

        project_name_map: dict[int, str] = {}
        for p in projects:
            project_name_map[p["id"]] = p["name"]
        task.log(f"Found {len(projects)} projects")

        task.log("Fetching time entries from Toggl API (this may take a while)...")
        try:
            rows = await toggl.get_time_entries(period_start, period_end)
        except Exception as e:
            task.error(f"Failed to fetch time entries: {e}")
            task.finish("error")
            return

        task.log(f"Received {len(rows)} time entry rows")

        # Aggregate per user, then per project name
        all_projects: set[str] = set()
        user_totals: dict[int, dict] = {}
        for row in rows:
            uid = row.get("user_id", 0)
            project_id = row.get("project_id")
            proj_name = project_name_map.get(project_id, "No Project") if project_id else "No Project"

            for te in row.get("time_entries", []):
                seconds = te.get("seconds", 0)
                if seconds <= 0:
                    continue
                if uid not in user_totals:
                    info = member_map.get(uid, {})
                    user_totals[uid] = {
                        "user_id": uid,
                        "name": row.get("username") or info.get("name"),
                        "email": info.get("email"),
                        "total_seconds": 0,
                        "projects": {},
                    }
                user_totals[uid]["total_seconds"] += seconds
                all_projects.add(proj_name)
                if proj_name not in user_totals[uid]["projects"]:
                    user_totals[uid]["projects"][proj_name] = 0
                user_totals[uid]["projects"][proj_name] += seconds

        grand_total = sum(round(d["total_seconds"] / 3600, 2) for d in user_totals.values())
        task.log(f"Aggregated: {len(user_totals)} users, {len(all_projects)} projects, {round(grand_total, 1)}h total")

        # ── Optionally save to DB (weekly granularity) ──
        saved_count = 0
        if save:
            from datetime import datetime as dt
            from sqlalchemy import delete as sa_delete

            task.log("Saving to database...")
            async with async_session() as db:
                # Build email → employee lookup
                emp_result = await db.execute(select(Employee))
                all_employees = emp_result.scalars().all()
                email_to_emp: dict[str, Employee] = {}
                for e in all_employees:
                    if e.email_work:
                        email_to_emp[e.email_work.lower()] = e
                    if e.email_personal:
                        k = e.email_personal.lower()
                        if k not in email_to_emp:
                            email_to_emp[k] = e

                task.log(f"Matched {len(email_to_emp)} employee emails")

                # Aggregate raw time entries per (email, date, project)
                from datetime import date as date_cls
                daily: dict[tuple[str, date_cls, str], float] = {}
                for row in rows:
                    uid = row.get("user_id", 0)
                    info = member_map.get(uid, {})
                    email = info.get("email")
                    if not email:
                        continue
                    email_lower = email.lower()
                    if email_lower not in email_to_emp:
                        continue

                    project_id = row.get("project_id")
                    proj_name = project_name_map.get(project_id, "No Project") if project_id else "No Project"

                    for te in row.get("time_entries", []):
                        seconds = te.get("seconds", 0)
                        if seconds <= 0:
                            continue
                        start_str = te.get("start", "")
                        if not start_str:
                            continue
                        start_dt = dt.fromisoformat(start_str.replace("Z", "+00:00"))
                        entry_date = start_dt.date()
                        key = (email_lower, entry_date, proj_name)
                        daily[key] = daily.get(key, 0) + seconds / 3600

                # Determine date range in this period → delete those days
                dates_in_period: set[date_cls] = set()
                for (_, d, _) in daily:
                    dates_in_period.add(d)

                if dates_in_period:
                    min_date = min(dates_in_period)
                    max_date = max(dates_in_period)
                    task.log(f"Clearing DB records {min_date} → {max_date}...")
                    await db.execute(
                        sa_delete(EmployeeProjectHours).where(
                            EmployeeProjectHours.period_date >= min_date,
                            EmployeeProjectHours.period_date <= max_date,
                        )
                    )

                # Insert daily records
                for (email_lower, entry_date, proj_name), hours in daily.items():
                    emp = email_to_emp.get(email_lower)
                    if not emp or hours <= 0:
                        continue
                    iso_year, iso_week, _ = entry_date.isocalendar()
                    db.add(EmployeeProjectHours(
                        employee_id=emp.employee_id,
                        period_date=entry_date,
                        period_year=iso_year,
                        period_week=iso_week,
                        project_name=proj_name,
                        total_hours=round(hours, 2),
                    ))
                    saved_count += 1

                await db.commit()
                task.log(f"Saved {saved_count} daily records to DB")

        task.log("Done!")
        task.finish("done")

    except Exception as e:
        task.error(f"Unexpected error: {e}")
        task.finish("error")


@router.post("/hr/toggl/calculate-payrolls", response_model=CalculatePayrollsResult)
async def calculate_payrolls_endpoint(
    year: int = Query(..., description="Start year"),
    month: int = Query(..., ge=1, le=12, description="Start month (1-12)"),
    year_to: int | None = Query(None, description="End year"),
    month_to: int | None = Query(None, description="End month"),
    db: AsyncSession = Depends(get_db),
    save: bool = Query(False, description="If true, save to DB"),
):
    """Calculate payrolls from toggl_raw_entries in DB.

    Reads raw entries per month, matches to employee contracts, calculates payroll lines.
    """
    y2 = year_to or year
    m2 = month_to or month

    # ── DB lookups ──
    employer_to_client = await _get_employer_to_client(db)

    emp_result = await db.execute(select(Employee))
    all_employees = emp_result.scalars().all()
    contract_result = await db.execute(select(Contract))
    all_contracts = contract_result.scalars().all()

    emp_contracts: dict[str, list] = {}
    for c in all_contracts:
        if c.contract_type in ("B2B", "DPP") and c.employer:
            emp_contracts.setdefault(c.employee_id, []).append(c)

    email_to_emp: dict[str, Employee] = {}
    for e in all_employees:
        if e.email_work:
            email_to_emp[e.email_work.lower()] = e
        if e.email_personal:
            k = e.email_personal.lower()
            if k not in email_to_emp:
                email_to_emp[k] = e

    # ── Iterate each month in range ──
    all_lines: list[PayrollLine] = []
    total_saved = 0
    cy, cm = year, month
    while (cy, cm) <= (y2, m2):
        # Read raw entries for this month from DB
        raw_result = await db.execute(
            select(TogglRawEntry).where(
                TogglRawEntry.period_year == cy,
                TogglRawEntry.period_month == cm,
            )
        )
        raw_entries = raw_result.scalars().all()

        # Build toggl_hours[email][(company, dpp)] = total_seconds
        toggl_hours: dict[str, dict[tuple[str, bool], int]] = {}
        for r in raw_entries:
            email = r.email.lower()
            key = (r.company, r.dpp)
            if email not in toggl_hours:
                toggl_hours[email] = {}
            toggl_hours[email][key] = toggl_hours[email].get(key, 0) + r.total_seconds

        lines: list[PayrollLine] = []
        matched_emp_ids: set[str] = set()
        for toggl_email, hour_buckets in toggl_hours.items():
            emp = email_to_emp.get(toggl_email)
            if not emp:
                continue
            matched_emp_ids.add(emp.employee_id)
            all_emp_contracts = emp_contracts.get(emp.employee_id, [])
            emp_name = f"{emp.first_name} {emp.last_name}"

            # Filter contracts valid in this month
            from calendar import monthrange
            month_start = date(cy, cm, 1)
            month_end = date(cy, cm, monthrange(cy, cm)[1])
            contracts = [
                c for c in all_emp_contracts
                if (not c.valid_from or c.valid_from <= month_end)
                and (not c.valid_to or c.valid_to >= month_start)
            ]

            # Deduplicate: if multiple contracts of same type+employer, keep the latest valid_from
            seen: dict[tuple, Contract] = {}
            for c in contracts:
                key = (c.contract_type, c.employer)
                if key not in seen or (c.valid_from and (not seen[key].valid_from or c.valid_from > seen[key].valid_from)):
                    seen[key] = c
            contracts = list(seen.values())

            for c in contracts:
                client = employer_to_client.get(c.employer, c.employer)
                is_dpp = c.contract_type == "DPP"
                total_seconds = hour_buckets.get((client, is_dpp), 0)
                hours = round(total_seconds / 3600, 2)
                rate = float(c.hourly_rate) if c.hourly_rate else None
                if rate is not None:
                    amount = round(rate * hours, 2)
                elif is_dpp and hours > 0:
                    amount = 10000.0
                else:
                    amount = None
                lines.append(PayrollLine(
                    employee_id=emp.employee_id, employee_name=emp_name,
                    contract_type=c.contract_type, employer=c.employer, company=client,
                    hourly_rate=rate, hours=hours, amount=amount,
                    currency=c.rate_currency or "CZK",
                ))

        for emp_id, contracts in emp_contracts.items():
            if emp_id in matched_emp_ids:
                continue
            emp = next((e for e in all_employees if e.employee_id == emp_id), None)
            if not emp:
                continue
            emp_name = f"{emp.first_name} {emp.last_name}"
            for c in contracts:
                client = employer_to_client.get(c.employer, c.employer)
                rate = float(c.hourly_rate) if c.hourly_rate else None
                lines.append(PayrollLine(
                    employee_id=emp.employee_id, employee_name=emp_name,
                    contract_type=c.contract_type, employer=c.employer, company=client,
                    hourly_rate=rate, hours=0, amount=0 if rate is not None else None,
                    currency=c.rate_currency or "CZK",
                ))

        lines.sort(key=lambda l: (l.employee_name, l.company, l.contract_type))
        all_lines.extend(lines)

        # Save if requested
        if save:
            from sqlalchemy import delete as sa_delete
            await db.execute(
                sa_delete(PayrollRecord).where(
                    PayrollRecord.period_year == cy,
                    PayrollRecord.period_month == cm,
                )
            )
            payment = date(cy + 1, 1, 15) if cm == 12 else date(cy, cm + 1, 15)
            for line in lines:
                if line.amount is None:
                    continue
                gross = line.amount
                if line.contract_type == "B2B":
                    sp_ee = sp_er = zp_ee = zp_er = tax = 0.0
                    net = gross
                elif line.contract_type == "DPP":
                    if gross > 10000:
                        sp_ee = round(gross * 0.071)
                        sp_er = round(gross * 0.248)
                        zp_ee = round(gross * 0.045)
                        zp_er = round(gross * 0.09)
                        tax = round(gross * 0.15)
                        net = gross - sp_ee - zp_ee - tax
                    else:
                        sp_ee = sp_er = zp_ee = zp_er = 0.0
                        tax = round(gross * 0.15)
                        net = gross - tax
                else:
                    continue
                db.add(PayrollRecord(
                    employee_id=line.employee_id, period_year=cy, period_month=cm,
                    gross_salary=gross, salary_currency=line.currency,
                    hours=line.hours, hourly_rate=line.hourly_rate,
                    tax_deducted=tax, social_insurance_employee=sp_ee,
                    social_insurance_employer=sp_er, health_insurance_employee=zp_ee,
                    health_insurance_employer=zp_er, net_salary=net,
                    payment_date=payment, company=line.company, contract_type=line.contract_type,
                ))
                total_saved += 1
            await db.commit()

        cm += 1
        if cm > 12:
            cm = 1
            cy += 1

    return CalculatePayrollsResult(
        workspace_name=toggl.WORKSPACE_NAME,
        period_year=year,
        period_month=month,
        lines=all_lines,
        saved_count=total_saved,
    )
