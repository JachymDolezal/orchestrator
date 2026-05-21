import uuid
from datetime import date, datetime

from sqlalchemy import Text, Date, Boolean, Integer, Numeric, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Employee(Base):
    __tablename__ = "employees"

    employee_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    first_name: Mapped[str] = mapped_column(Text, nullable=False)
    last_name: Mapped[str] = mapped_column(Text, nullable=False)
    maiden_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    birth_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    personal_id_type: Mapped[str | None] = mapped_column(Text, nullable=True)  # OP, pas, povolení k pobytu
    personal_id_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    nationality: Mapped[str | None] = mapped_column(Text, nullable=True)
    gender: Mapped[str | None] = mapped_column(Text, nullable=True)  # muž, žena, neuvedeno

    # Contact
    email_work: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_personal: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone_work: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone_personal: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Permanent address
    addr_street: Mapped[str | None] = mapped_column(Text, nullable=True)
    addr_city: Mapped[str | None] = mapped_column(Text, nullable=True)
    addr_zip: Mapped[str | None] = mapped_column(Text, nullable=True)
    addr_country: Mapped[str] = mapped_column(Text, nullable=False, default="CZ")
    # Mailing address
    mail_street: Mapped[str | None] = mapped_column(Text, nullable=True)
    mail_city: Mapped[str | None] = mapped_column(Text, nullable=True)
    mail_zip: Mapped[str | None] = mapped_column(Text, nullable=True)
    mail_country: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Work
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)  # Probation, Employed, Suspended, Dismissed, Resigned
    department: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[str | None] = mapped_column(Text, nullable=True)
    manager_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    employment_type: Mapped[str | None] = mapped_column(Text, nullable=True)  # HPP, DPČ, DPP, B2B, INTERNSHIP
    work_location: Mapped[str | None] = mapped_column(Text, nullable=True)  # office, remote, hybrid
    seniority_level: Mapped[str | None] = mapped_column(Text, nullable=True)  # junior, mid, senior, lead, manager

    # Financial
    bank_account: Mapped[str | None] = mapped_column(Text, nullable=True)
    tax_residence: Mapped[str] = mapped_column(Text, nullable=False, default="CZ")
    tax_discount_children: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tax_discount_spouse: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    student_loan: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pension_pillar_3: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pension_employer_pct: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    health_insurer_code: Mapped[str | None] = mapped_column(Text, nullable=True)  # 111, 201, 205, 207, 209, 211, 213
    health_insurer_valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Extended fields (from onboarding)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    birth_place: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_addr_street: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_addr_city: Mapped[str | None] = mapped_column(Text, nullable=True)
    work_addr_zip: Mapped[str | None] = mapped_column(Text, nullable=True)
    ico: Mapped[str | None] = mapped_column(Text, nullable=True)
    epc: Mapped[str | None] = mapped_column(Text, nullable=True)
    iban: Mapped[str | None] = mapped_column(Text, nullable=True)
    swift: Mapped[str | None] = mapped_column(Text, nullable=True)
    discord_name: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
