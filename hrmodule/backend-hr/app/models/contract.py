import uuid
from datetime import date, datetime

from sqlalchemy import Text, Date, Boolean, Integer, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Contract(Base):
    __tablename__ = "contracts"

    contract_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    employee_id: Mapped[str] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=False)
    employer: Mapped[str | None] = mapped_column(Text, nullable=True)
    contract_type: Mapped[str | None] = mapped_column(Text, nullable=True)  # HPP, DPČ, DPP, B2B, INTERNSHIP
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    weekly_hours: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    notice_period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    probation_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    non_compete_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    remote_allowed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    signed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    hourly_rate: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    monthly_rate: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    rate_currency: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_contract_id: Mapped[str | None] = mapped_column(Text, ForeignKey("contracts.contract_id"), nullable=True)
    gdpr_consent: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Amendment(Base):
    __tablename__ = "amendments"

    amendment_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    contract_id: Mapped[str] = mapped_column(Text, ForeignKey("contracts.contract_id"), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    document_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
