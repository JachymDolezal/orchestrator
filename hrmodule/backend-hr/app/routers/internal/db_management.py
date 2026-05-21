"""Database export/import endpoints for Settings page.

Exports as ZIP: data.json + documents/ folder with PDF files from MinIO.
"""

import io
import json
import zipfile
import logging
from datetime import date, datetime
from decimal import Decimal

from fastapi import Depends, UploadFile, File
from fastapi.responses import Response
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.employee import Employee
from app.models.contract import Contract, Amendment
from app.models.payroll import PayrollRecord, SalaryChange
from app.models.document import EmployeeDocument
from app.models.project_hours import EmployeeProjectHours
from app.models.project_revenue import ProjectRevenue
from app.models.project_mapping import ProjectMapping
from app.models.toggl_raw import TogglRawEntry
from app.models.contract_template import ContractTemplate
from app.models.company import Company
from app.models.workflow import Workflow
from app.models.gallery_image import GalleryImage
from app.routers.internal import router
from app import minio_client

logger = logging.getLogger(__name__)


def _serialize(obj):
    """JSON serializer for dates, datetimes, and decimals."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")


def _row_to_dict(row) -> dict:
    """Convert a SQLAlchemy model instance to a plain dict."""
    return {c.key: getattr(row, c.key) for c in row.__table__.columns}


@router.get("/db/export")
async def export_db(db: AsyncSession = Depends(get_db)):
    """Export the entire database as ZIP: data.json + documents/ with PDF files."""
    employees = (await db.execute(select(Employee))).scalars().all()
    contracts = (await db.execute(select(Contract))).scalars().all()
    amendments = (await db.execute(select(Amendment))).scalars().all()
    payroll = (await db.execute(select(PayrollRecord))).scalars().all()
    salary_changes = (await db.execute(select(SalaryChange))).scalars().all()
    documents = (await db.execute(select(EmployeeDocument))).scalars().all()
    project_hours = (await db.execute(select(EmployeeProjectHours))).scalars().all()
    project_revenues = (await db.execute(select(ProjectRevenue))).scalars().all()
    project_mappings = (await db.execute(select(ProjectMapping))).scalars().all()
    toggl_raw = (await db.execute(select(TogglRawEntry))).scalars().all()

    from app.models.onboarding import OnboardingTemplate, OnboardingCandidate
    onb_templates = (await db.execute(select(OnboardingTemplate))).scalars().all()
    onb_candidates = (await db.execute(select(OnboardingCandidate))).scalars().all()
    contract_templates = (await db.execute(select(ContractTemplate))).scalars().all()
    companies = (await db.execute(select(Company))).scalars().all()
    workflows = (await db.execute(select(Workflow))).scalars().all()
    gallery_images = (await db.execute(select(GalleryImage))).scalars().all()

    data = {
        "employees": [_row_to_dict(r) for r in employees],
        "contracts": [_row_to_dict(r) for r in contracts],
        "amendments": [_row_to_dict(r) for r in amendments],
        "payroll_records": [_row_to_dict(r) for r in payroll],
        "salary_changes": [_row_to_dict(r) for r in salary_changes],
        "documents": [_row_to_dict(r) for r in documents],
        "project_hours": [_row_to_dict(r) for r in project_hours],
        "project_revenues": [_row_to_dict(r) for r in project_revenues],
        "project_mappings": [_row_to_dict(r) for r in project_mappings],
        "toggl_raw_entries": [_row_to_dict(r) for r in toggl_raw],
        "onboarding_templates": [_row_to_dict(r) for r in onb_templates],
        "onboarding_candidates": [_row_to_dict(r) for r in onb_candidates],
        "contract_templates": [_row_to_dict(r) for r in contract_templates],
        "companies": [_row_to_dict(r) for r in companies],
        "workflows": [_row_to_dict(r) for r in workflows],
        "gallery_images": [_row_to_dict(r) for r in gallery_images],
    }

    json_content = json.dumps(data, default=_serialize, ensure_ascii=False, indent=2)

    # Build ZIP in memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("data.json", json_content)

        # Add document files from MinIO
        for doc in documents:
            if not doc.file:
                continue
            try:
                file_data, _ = await minio_client.get_file(doc.file)
                zf.writestr(doc.file, file_data)
            except Exception as e:
                logger.warning("Failed to export document %s: %s", doc.file, e)

        # Add gallery image files from MinIO
        for img in gallery_images:
            try:
                file_data, _ = await minio_client.get_file(img.key)
                zf.writestr(f"gallery/{img.key}", file_data)
            except Exception as e:
                logger.warning("Failed to export gallery image %s: %s", img.key, e)

    buf.seek(0)
    ts = datetime.now().strftime('%Y%m%d-%H%M%S')

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=workforce-hub-export-{ts}.zip"},
    )


@router.post("/db/import")
async def import_db(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Import database from ZIP (data.json + documents/) or legacy JSON."""
    content = await file.read()

    # Detect format: ZIP or plain JSON
    is_zip = content[:4] == b'PK\x03\x04'

    if is_zip:
        zf = zipfile.ZipFile(io.BytesIO(content))
        json_content = zf.read("data.json")
        data = json.loads(json_content)
    else:
        data = json.loads(content)
        zf = None

    # Delete all existing data (order matters for FK constraints)
    from app.models.onboarding import OnboardingCandidate, OnboardingTemplate
    await db.execute(delete(GalleryImage))
    await db.execute(delete(OnboardingCandidate))
    await db.execute(delete(OnboardingTemplate))
    await db.execute(delete(ContractTemplate))
    await db.execute(delete(Company))
    await db.execute(delete(Workflow))
    await db.execute(delete(TogglRawEntry))
    await db.execute(delete(ProjectMapping))
    await db.execute(delete(ProjectRevenue))
    await db.execute(delete(EmployeeProjectHours))
    await db.execute(delete(EmployeeDocument))
    await db.execute(delete(SalaryChange))
    await db.execute(delete(PayrollRecord))
    await db.execute(delete(Amendment))
    await db.execute(delete(Contract))
    await db.execute(delete(Employee))

    def _parse_date(val):
        if val is None:
            return None
        if isinstance(val, str):
            return date.fromisoformat(val) if len(val) == 10 else datetime.fromisoformat(val)
        return val

    DATE_FIELDS = {"birth_date", "hire_date", "end_date", "valid_from", "valid_to",
                   "probation_end_date", "signed_date", "change_date", "payment_date",
                   "expiry_date", "health_insurer_valid_from", "period_date"}
    DATETIME_FIELDS = {"uploaded_at", "created_at", "submitted_at", "expires_at", "updated_at"}

    def _fix_dates(row: dict) -> dict:
        for k, v in row.items():
            if k in DATE_FIELDS and v is not None:
                row[k] = _parse_date(v)
            elif k in DATETIME_FIELDS and v is not None:
                row[k] = datetime.fromisoformat(v) if isinstance(v, str) else v
        return row

    counts = {}

    for emp in data.get("employees", []):
        db.add(Employee(**_fix_dates(emp)))
    counts["employees"] = len(data.get("employees", []))
    await db.flush()

    for c in data.get("contracts", []):
        db.add(Contract(**_fix_dates(c)))
    counts["contracts"] = len(data.get("contracts", []))
    await db.flush()

    for a in data.get("amendments", []):
        db.add(Amendment(**_fix_dates(a)))
    counts["amendments"] = len(data.get("amendments", []))

    for p in data.get("payroll_records", []):
        db.add(PayrollRecord(**_fix_dates(p)))
    counts["payroll_records"] = len(data.get("payroll_records", []))

    for sc in data.get("salary_changes", []):
        db.add(SalaryChange(**_fix_dates(sc)))
    counts["salary_changes"] = len(data.get("salary_changes", []))

    for doc in data.get("documents", []):
        db.add(EmployeeDocument(**_fix_dates(doc)))
    counts["documents"] = len(data.get("documents", []))

    for ph in data.get("project_hours", []):
        db.add(EmployeeProjectHours(**_fix_dates(ph)))
    counts["project_hours"] = len(data.get("project_hours", []))

    for pr in data.get("project_revenues", []):
        db.add(ProjectRevenue(**_fix_dates(pr)))
    counts["project_revenues"] = len(data.get("project_revenues", []))

    for pm in data.get("project_mappings", []):
        db.add(ProjectMapping(**_fix_dates(pm)))
    counts["project_mappings"] = len(data.get("project_mappings", []))

    for tr in data.get("toggl_raw_entries", []):
        db.add(TogglRawEntry(**_fix_dates(tr)))
    counts["toggl_raw_entries"] = len(data.get("toggl_raw_entries", []))

    for ot in data.get("onboarding_templates", []):
        db.add(OnboardingTemplate(**_fix_dates(ot)))
    counts["onboarding_templates"] = len(data.get("onboarding_templates", []))
    await db.flush()

    for oc in data.get("onboarding_candidates", []):
        db.add(OnboardingCandidate(**_fix_dates(oc)))
    counts["onboarding_candidates"] = len(data.get("onboarding_candidates", []))

    for ct in data.get("contract_templates", []):
        db.add(ContractTemplate(**_fix_dates(ct)))
    counts["contract_templates"] = len(data.get("contract_templates", []))

    for co in data.get("companies", []):
        db.add(Company(**_fix_dates(co)))
    counts["companies"] = len(data.get("companies", []))

    for wf in data.get("workflows", []):
        db.add(Workflow(**_fix_dates(wf)))
    counts["workflows"] = len(data.get("workflows", []))

    for gi in data.get("gallery_images", []):
        db.add(GalleryImage(**_fix_dates(gi)))
    counts["gallery_images"] = len(data.get("gallery_images", []))

    await db.commit()

    # Restore document files to MinIO from ZIP
    doc_count = 0
    gallery_count = 0
    if zf:
        for name in zf.namelist():
            if name.startswith("documents/") and name != "documents/":
                try:
                    file_data = zf.read(name)
                    content_type = "application/pdf" if name.endswith(".pdf") else "application/octet-stream"
                    await minio_client.upload_file(name, file_data, content_type)
                    doc_count += 1
                except Exception as e:
                    logger.warning("Failed to import document %s: %s", name, e)
            elif name.startswith("gallery/") and name != "gallery/":
                try:
                    file_data = zf.read(name)
                    # Store under original key (without gallery/ prefix)
                    original_key = name[len("gallery/"):]
                    content_type = "image/jpeg"
                    if original_key.endswith(".png"):
                        content_type = "image/png"
                    elif original_key.endswith(".gif"):
                        content_type = "image/gif"
                    elif original_key.endswith(".webp"):
                        content_type = "image/webp"
                    elif original_key.endswith(".svg"):
                        content_type = "image/svg+xml"
                    await minio_client.upload_file(original_key, file_data, content_type)
                    gallery_count += 1
                except Exception as e:
                    logger.warning("Failed to import gallery image %s: %s", name, e)
        zf.close()

    counts["document_files"] = doc_count
    counts["gallery_files"] = gallery_count

    return {"imported": counts}
