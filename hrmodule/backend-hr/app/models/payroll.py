import uuid
from datetime import date, datetime

from sqlalchemy import Text, Date, Integer, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class PayrollRecord(Base):
    __tablename__ = "payroll_records"

    payroll_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    employee_id: Mapped[str] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    gross_salary: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    salary_currency: Mapped[str] = mapped_column(Text, nullable=False, default="CZK")
    bonus: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    bonus_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    overtime_pay: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    tax_deducted: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    social_insurance_employee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    social_insurance_employer: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    health_insurance_employee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    health_insurance_employer: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    net_salary: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    hours: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    hourly_rate: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    company: Mapped[str | None] = mapped_column(Text, nullable=True)
    contract_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    payslip_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SalaryChange(Base):
    __tablename__ = "salary_changes"

    change_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    employee_id: Mapped[str] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=False)
    change_date: Mapped[date] = mapped_column(Date, nullable=False)
    old_gross: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    new_gross: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
