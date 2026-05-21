"""Contract template CRUD + document generation from markdown templates."""

import io
import re
import uuid
from datetime import date, datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.contract_template import ContractTemplate
from app.models.contract import Contract
from app.models.employee import Employee
from app.models.company import Company
from app.models.document import EmployeeDocument
from app.routers.internal import router


# ── Variable registry ──

AVAILABLE_VARIABLES: dict[str, tuple[str, str, str]] = {
    # key: (source, field, czech_label)
    "JMENO": ("employee", "first_name", "Jméno"),
    "PRIJMENI": ("employee", "last_name", "Příjmení"),
    "TITUL": ("employee", "title", "Titul"),
    "RODNE_CISLO": ("employee", "birth_number", "Rodné číslo"),
    "DATUM_NAROZENI": ("employee", "birth_date", "Datum narození"),
    "MISTO_NAROZENI": ("employee", "birth_place", "Místo narození"),
    "ADRESA_ULICE": ("employee", "addr_street", "Adresa — ulice"),
    "ADRESA_MESTO": ("employee", "addr_city", "Adresa — město"),
    "ADRESA_PSC": ("employee", "addr_zip", "Adresa — PSČ"),
    "ADRESA": ("employee", "full_address", "Adresa (celá)"),
    "ICO": ("employee", "ico", "IČO"),
    "BANKOVNI_UCET": ("employee", "bank_account", "Číslo účtu"),
    "IBAN": ("employee", "iban", "IBAN"),
    "SWIFT": ("employee", "swift", "SWIFT"),
    "EMAIL": ("employee", "email_personal", "E-mail"),
    "TELEFON": ("employee", "phone_personal", "Telefon"),
    "ZAMESTNAVATEL": ("company", "name", "Zaměstnavatel (krátký název)"),
    "ZAMESTNAVATEL_NAZEV": ("company", "full_name", "Zaměstnavatel (plný název)"),
    "ZAMESTNAVATEL_ICO": ("company", "ico", "Zaměstnavatel — IČO"),
    "ZAMESTNAVATEL_SIDLO": ("company", "address", "Zaměstnavatel — sídlo"),
    "ZAMESTNAVATEL_KONTAKT": ("company", "contact_person", "Zaměstnavatel — kontaktní osoba"),
    "ZAMESTNAVATEL_EMAIL": ("company", "contact_email", "Zaměstnavatel — e-mail"),
    "ZAMESTNAVATEL_TELEFON": ("company", "contact_phone", "Zaměstnavatel — telefon"),
    "TYP_SMLOUVY": ("contract", "contract_type", "Typ smlouvy"),
    "PLATNOST_OD": ("contract", "valid_from", "Platnost od"),
    "PLATNOST_DO": ("contract", "valid_to", "Platnost do"),
    "HODINOVA_SAZBA": ("contract", "hourly_rate", "Hodinová sazba"),
    "MESICNI_SAZBA": ("contract", "monthly_rate", "Měsíční sazba"),
    "MENA": ("contract", "rate_currency", "Měna"),
    "HODINY_TYDNE": ("contract", "weekly_hours", "Hodiny týdně"),
    "VYPOVEDNI_DOBA": ("contract", "notice_period_days", "Výpovědní doba (dny)"),
    "ZKUSEBNI_DOBA_DO": ("contract", "probation_end_date", "Zkušební doba do"),
    "DATUM_PODPISU": ("contract", "signed_date", "Datum podpisu smlouvy"),
    "DATUM_PODPISU_SMLOUVY": ("parent", "signed_date", "Datum podpisu původní smlouvy (pro dodatky)"),
    "DATUM_DNES": ("system", "today", "Dnešní datum"),
}

_CZ_MONTHS = [
    "", "ledna", "února", "března", "dubna", "května", "června",
    "července", "srpna", "září", "října", "listopadu", "prosince",
]


def _fmt_date(d: date | None) -> str:
    if d is None:
        return "—"
    return f"{d.day}. {d.month}. {d.year}"


def _fmt_value(val) -> str:
    if val is None:
        return "—"
    if isinstance(val, date):
        return _fmt_date(val)
    if isinstance(val, (int, float)):
        return str(val).replace(".", ",")
    return str(val)


def _resolve_variables(emp: Employee, contract: Contract, company: Company | None = None, parent: Contract | None = None) -> dict[str, str]:
    """Resolve all template variables from employee + contract + company + parent contract data."""
    result = {}
    for key, (source, field, _label) in AVAILABLE_VARIABLES.items():
        if source == "system":
            if field == "today":
                result[key] = _fmt_date(date.today())
            continue

        if source == "employee":
            if field == "full_address":
                parts = [emp.addr_street, emp.addr_city, emp.addr_zip]
                result[key] = ", ".join(p for p in parts if p) or "—"
            else:
                result[key] = _fmt_value(getattr(emp, field, None))
        elif source == "contract":
            result[key] = _fmt_value(getattr(contract, field, None))
        elif source == "company":
            if company:
                result[key] = _fmt_value(getattr(company, field, None))
            else:
                result[key] = "—"
        elif source == "parent":
            if parent:
                result[key] = _fmt_value(getattr(parent, field, None))
            else:
                result[key] = "—"

    return result


def _substitute(body: str, variables: dict[str, str]) -> str:
    """Replace {{VARIABLE}} placeholders with resolved values."""
    def replacer(match):
        key = match.group(1)
        return variables.get(key, match.group(0))
    return re.sub(r"\{\{(\w+)\}\}", replacer, body)


def _determine_rate_type(contract: Contract) -> str:
    has_monthly = contract.monthly_rate is not None and float(contract.monthly_rate) > 0
    has_hourly = contract.hourly_rate is not None and float(contract.hourly_rate) > 0
    if has_monthly and not has_hourly:
        return "monthly"
    if has_hourly and not has_monthly:
        return "hourly"
    if has_hourly and has_monthly:
        return "combined"
    return "unknown"


async def _find_template(contract: Contract, db: AsyncSession, template_id: str | None = None, doc_type: str = "contract") -> ContractTemplate | None:
    """Auto-select or fetch a specific template."""
    if template_id:
        t = (await db.execute(select(ContractTemplate).where(ContractTemplate.id == template_id))).scalar_one_or_none()
        return t

    rate_type = _determine_rate_type(contract)
    result = await db.execute(
        select(ContractTemplate).where(ContractTemplate.is_active == True)
    )
    templates = result.scalars().all()

    # Best match: contract_type + rate_type + doc_type
    for t in templates:
        rules = t.selection_rules or {}
        if (rules.get("contract_type") == contract.contract_type
                and rules.get("doc_type", "contract") == doc_type
                and ("rate_type" not in rules or rules["rate_type"] == rate_type)):
            return t

    # Fallback: contract_type + doc_type (ignore rate_type)
    for t in templates:
        rules = t.selection_rules or {}
        if (rules.get("contract_type") == contract.contract_type
                and rules.get("doc_type", "contract") == doc_type):
            return t

    # No match — return None (do NOT fallback to wrong doc_type)
    return None


# ── Schemas ──

class TemplateCreate(BaseModel):
    name: str
    body: str = ""
    selection_rules: dict = {}
    is_active: bool = True


class TemplateOut(BaseModel):
    id: str
    name: str
    body: str
    selection_rules: dict
    is_active: bool
    created_at: datetime
    updated_at: datetime
    model_config = {"from_attributes": True}


class GenerateRequest(BaseModel):
    template_id: str | None = None
    doc_type: str = "contract"  # "contract" or "amendment"


class GenerateResponse(BaseModel):
    template_id: str
    template_name: str
    preview_markdown: str
    variables: dict[str, str]


class SavePdfRequest(BaseModel):
    markdown: str
    template_name: str = "Contract"
    doc_type: str = "contract"  # "contract", "amendment", "termination"


class VariableInfo(BaseModel):
    key: str
    placeholder: str
    source: str
    field: str
    label: str


# ── Template CRUD ──

@router.get("/hr/contract-templates", response_model=list[TemplateOut])
async def list_templates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ContractTemplate).order_by(ContractTemplate.name))
    return [TemplateOut.model_validate(t) for t in result.scalars().all()]


@router.post("/hr/contract-templates", response_model=TemplateOut)
async def create_template(data: TemplateCreate, db: AsyncSession = Depends(get_db)):
    t = ContractTemplate(
        name=data.name,
        body=data.body,
        selection_rules=data.selection_rules,
        is_active=data.is_active,
    )
    db.add(t)
    await db.commit()
    await db.refresh(t)
    return TemplateOut.model_validate(t)


@router.put("/hr/contract-templates/{template_id}", response_model=TemplateOut)
async def update_template(template_id: str, data: TemplateCreate, db: AsyncSession = Depends(get_db)):
    t = (await db.execute(select(ContractTemplate).where(ContractTemplate.id == template_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    t.name = data.name
    t.body = data.body
    t.selection_rules = data.selection_rules
    t.is_active = data.is_active
    await db.commit()
    await db.refresh(t)
    return TemplateOut.model_validate(t)


@router.delete("/hr/contract-templates/{template_id}")
async def delete_template(template_id: str, db: AsyncSession = Depends(get_db)):
    t = (await db.execute(select(ContractTemplate).where(ContractTemplate.id == template_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    await db.delete(t)
    await db.commit()
    return {"deleted": True}


@router.get("/hr/contract-templates/variables", response_model=list[VariableInfo])
async def list_variables():
    """List all available template variables."""
    return [
        VariableInfo(key=k, placeholder=f"{{{{{k}}}}}", source=src, field=fld, label=lbl)
        for k, (src, fld, lbl) in AVAILABLE_VARIABLES.items()
    ]


# ── Document generation ──

@router.post("/hr/employees/{employee_id}/contracts/{contract_id}/generate-document", response_model=GenerateResponse)
async def generate_document(
    employee_id: str,
    contract_id: str,
    data: GenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate a contract document preview from a template with variables resolved."""
    emp = (await db.execute(select(Employee).where(Employee.employee_id == employee_id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    contract = (await db.execute(
        select(Contract).where(Contract.contract_id == contract_id, Contract.employee_id == employee_id)
    )).scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    # Load parent contract (for amendments/terminations)
    parent = None
    if contract.parent_contract_id:
        parent = (await db.execute(
            select(Contract).where(Contract.contract_id == contract.parent_contract_id)
        )).scalar_one_or_none()

    if data.doc_type in ("amendment", "termination"):
        # Amendment needs parent's signed_date
        if parent and not parent.signed_date:
            raise HTTPException(status_code=400, detail=f"Cannot generate {data.doc_type} — the original contract is missing Signing Date. Please fill it in first.")
        if not parent and not contract.signed_date:
            raise HTTPException(status_code=400, detail=f"Cannot generate {data.doc_type} — contract is missing Signing Date and has no parent contract linked. Set parent_contract_id or fill in Signing Date.")

    template = await _find_template(contract, db, data.template_id, data.doc_type)
    if not template:
        doc_label = "amendment" if data.doc_type == "amendment" else "contract"
        raise HTTPException(status_code=404, detail=f"No {doc_label} template found for {contract.contract_type}. Create one in Settings → Contract Templates.")

    # Look up company by contract employer name
    company = None
    if contract.employer:
        company = (await db.execute(
            select(Company).where(Company.name == contract.employer)
        )).scalar_one_or_none()

    variables = _resolve_variables(emp, contract, company, parent)
    preview = _substitute(template.body, variables)

    return GenerateResponse(
        template_id=template.id,
        template_name=template.name,
        preview_markdown=preview,
        variables=variables,
    )


@router.post("/hr/employees/{employee_id}/contracts/{contract_id}/save-document-pdf")
async def save_document_pdf(
    employee_id: str,
    contract_id: str,
    data: SavePdfRequest,
    db: AsyncSession = Depends(get_db),
):
    """Render markdown to PDF, store in MinIO, link to contract."""
    from app import minio_client

    emp = (await db.execute(select(Employee).where(Employee.employee_id == employee_id))).scalar_one_or_none()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    contract = (await db.execute(
        select(Contract).where(Contract.contract_id == contract_id, Contract.employee_id == employee_id)
    )).scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    pdf_bytes = _render_markdown_pdf(data.markdown, data.template_name, emp)

    key = f"documents/{employee_id}/{uuid.uuid4()}.pdf"
    await minio_client.upload_file(key, pdf_bytes, "application/pdf")

    doc = EmployeeDocument(
        employee_id=employee_id,
        contract_id=contract_id,
        doc_type={"contract": "smlouva", "amendment": "dodatek", "termination": "jine"}.get(data.doc_type, "smlouva"),
        file=key,
        note=f"Generated from template: {data.template_name}",
    )
    db.add(doc)

    contract.document_file = key
    await db.commit()
    await db.refresh(doc)

    return {
        "document_id": doc.document_id,
        "file": key,
        "contract_id": contract_id,
    }


# ── Markdown → PDF renderer ──

def _render_markdown_pdf(markdown_text: str, title: str, emp: Employee) -> bytes:
    """Render markdown to PDF with Czech diacritics support."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_margins(20, 25, 20)  # left, top, right
    pdf.set_auto_page_break(auto=True, margin=25)  # bottom

    font_dir = "/usr/share/fonts/truetype/dejavu"
    pdf.add_font("DejaVu", "", f"{font_dir}/DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", f"{font_dir}/DejaVuSans-Bold.ttf")

    pdf.add_page()
    pdf.set_font("DejaVu", "", 9)

    lines = markdown_text.split("\n")
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()

        if not stripped:
            pdf.ln(3)
            i += 1
            continue

        # Headings — use multi_cell for word wrap
        if stripped.startswith("# "):
            pdf.set_font("DejaVu", "B", 13)
            pdf.multi_cell(0, 7, stripped[2:])
            pdf.ln(2)
            pdf.set_font("DejaVu", "", 9)
            i += 1
            continue
        if stripped.startswith("## "):
            pdf.set_font("DejaVu", "B", 11)
            pdf.multi_cell(0, 6, stripped[3:])
            pdf.ln(1)
            pdf.set_font("DejaVu", "", 9)
            i += 1
            continue
        if stripped.startswith("### "):
            pdf.set_font("DejaVu", "B", 9)
            pdf.multi_cell(0, 6, stripped[4:])
            pdf.set_font("DejaVu", "", 9)
            i += 1
            continue

        # Horizontal rule
        if stripped in ("---", "***", "___"):
            y = pdf.get_y()
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(3)
            i += 1
            continue

        # Table — collect all table rows
        if "|" in stripped and stripped.startswith("|"):
            table_rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip()
                # Skip separator rows (|---|---|)
                if re.match(r"^\|[\s\-:|]+\|$", row):
                    i += 1
                    continue
                cells = [c.strip() for c in row.split("|")[1:-1]]
                table_rows.append(cells)
                i += 1
            _render_table(pdf, table_rows)
            pdf.ln(3)
            continue

        # Bullet list
        if stripped.startswith("- ") or stripped.startswith("* "):
            text = stripped[2:]
            indent = 10
            x_start = pdf.l_margin + indent
            w_avail = pdf.w - pdf.r_margin - x_start
            pdf.set_x(x_start)
            pdf.cell(pdf.get_string_width("\u2022 "), 5, "\u2022 ")
            _write_rich_text(pdf, text, w_avail - pdf.get_string_width("\u2022 "))
            pdf.ln(5)
            i += 1
            continue

        # Regular paragraph — handle inline bold with word wrap
        _write_rich_text(pdf, stripped, pdf.w - pdf.l_margin - pdf.r_margin)
        pdf.ln(4)
        i += 1

    return pdf.output()


def _render_table(pdf, rows: list[list[str]]):
    """Render a markdown table into the PDF."""
    if not rows:
        return

    num_cols = max(len(r) for r in rows)
    if num_cols == 0:
        return

    usable_w = pdf.w - pdf.l_margin - pdf.r_margin
    col_w = usable_w / num_cols
    line_h = 5

    for row_idx, cells in enumerate(rows):
        # Pad cells if needed
        while len(cells) < num_cols:
            cells.append("")

        # Calculate row height based on tallest cell
        cell_lines = []
        max_lines = 1
        for cell_text in cells:
            wrapped = _wrap_text(pdf, _strip_bold(cell_text), col_w - 4)
            cell_lines.append(wrapped)
            max_lines = max(max_lines, len(wrapped))

        row_h = max_lines * line_h + 2

        # Check page break
        if pdf.get_y() + row_h > pdf.h - pdf.b_margin:
            pdf.add_page()

        y_start = pdf.get_y()

        # Draw cells
        for col_idx, wrapped in enumerate(cell_lines):
            x = pdf.l_margin + col_idx * col_w
            # Draw cell border
            pdf.rect(x, y_start, col_w, row_h)
            # Write text
            if row_idx == 0:
                pdf.set_font("DejaVu", "B", 9)
            else:
                pdf.set_font("DejaVu", "", 9)
            for line_idx, text_line in enumerate(wrapped):
                pdf.set_xy(x + 2, y_start + 1 + line_idx * line_h)
                pdf.cell(col_w - 4, line_h, text_line)

        pdf.set_y(y_start + row_h)

    pdf.set_font("DejaVu", "", 9)


def _wrap_text(pdf, text: str, max_w: float) -> list[str]:
    """Wrap text to fit within max_w. Returns list of lines."""
    if not text:
        return [""]
    words = text.split()
    lines = []
    current = ""
    for word in words:
        test = f"{current} {word}".strip()
        if pdf.get_string_width(test) <= max_w:
            current = test
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _strip_bold(text: str) -> str:
    """Remove **bold** markers from text."""
    return re.sub(r"\*\*(.*?)\*\*", r"\1", text)


def _write_rich_text(pdf, text: str, max_w: float):
    """Write text with **bold** support and proper word wrapping.

    Preserves "glued" tokens — e.g. „**Občanský zákoník**") keeps the
    opening quote glued to the bold text, and closing quotes glued to the
    last bold word, so they never break apart across lines.
    """
    line_h = 5
    page_w = pdf.w - pdf.l_margin - pdf.r_margin

    # Build tokens: list of (text, is_bold, glued_to_prev)
    # A token is "glued" to the previous one if there was no space between them
    # in the original text.
    segments = re.split(r"(\*\*.*?\*\*)", text)
    tokens: list[tuple[str, bool, bool]] = []  # (word, is_bold, glued_to_prev)

    pos = 0  # track position in original text for glue detection
    for seg in segments:
        if not seg:
            continue
        is_bold = seg.startswith("**") and seg.endswith("**")
        content = seg[2:-2] if is_bold else seg

        words = content.split()
        for wi, w in enumerate(words):
            if wi == 0 and tokens:
                # Check if glued: find this segment's start in original text
                # and see if previous char was a space
                seg_start = text.find(seg, pos)
                glued = seg_start > 0 and text[seg_start - 1] not in (" ", "\t")
                if is_bold:
                    # For bold, check char before **
                    bold_start = text.find("**" + content.split()[0], pos)
                    glued = bold_start > 0 and text[bold_start - 1] not in (" ", "\t")
            elif wi > 0:
                glued = False  # words within same segment are space-separated
            else:
                glued = False

            tokens.append((w, is_bold, glued))

        # Advance pos past this segment
        idx = text.find(seg, pos)
        if idx >= 0:
            pos = idx + len(seg)

    if not tokens:
        return

    # Group glued tokens into render groups — each group wraps as a unit
    groups: list[list[tuple[str, bool]]] = []
    for word, is_bold, glued in tokens:
        if glued and groups:
            groups[-1].append((word, is_bold))
        else:
            groups.append([(word, is_bold)])

    x = pdf.get_x()
    first_on_line = True

    for group in groups:
        # Measure full group width
        group_w = 0
        for gi, (word, is_bold) in enumerate(group):
            pdf.set_font("DejaVu", "B" if is_bold else "", 9)
            group_w += pdf.get_string_width(word)

        pdf.set_font("DejaVu", "", 9)
        space_w = pdf.get_string_width(" ") if not first_on_line else 0

        if not first_on_line and x + space_w + group_w > pdf.l_margin + page_w:
            pdf.ln(line_h)
            pdf.set_x(pdf.l_margin)
            x = pdf.l_margin
            first_on_line = True
            space_w = 0

        if not first_on_line:
            pdf.cell(space_w, line_h, " ")
            x += space_w

        # Render each word in the group (no spaces between glued words)
        for word, is_bold in group:
            pdf.set_font("DejaVu", "B" if is_bold else "", 9)
            w_w = pdf.get_string_width(word)
            pdf.cell(w_w, line_h, word)
            x += w_w

        first_on_line = False

    pdf.set_font("DejaVu", "", 9)
