import uuid
from datetime import date, datetime

from sqlalchemy import Text, Integer, Date, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class EmployeeProjectHours(Base):
    __tablename__ = "employee_project_hours"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    employee_id: Mapped[str] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=False)
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_week: Mapped[int] = mapped_column(Integer, nullable=False)
    project_name: Mapped[str] = mapped_column(Text, nullable=False)
    total_hours: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
