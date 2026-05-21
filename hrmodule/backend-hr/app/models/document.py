import uuid
from datetime import date, datetime

from sqlalchemy import Text, Date, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class EmployeeDocument(Base):
    __tablename__ = "employee_documents"

    document_id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    employee_id: Mapped[str] = mapped_column(Text, ForeignKey("employees.employee_id"), nullable=False)
    contract_id: Mapped[str | None] = mapped_column(Text, ForeignKey("contracts.contract_id"), nullable=True)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    file: Mapped[str] = mapped_column(Text, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    signed_by_employee: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    signed_by_hr: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
