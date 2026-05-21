import uuid
from datetime import datetime

from sqlalchemy import Text, Integer, Numeric, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class ProjectRevenue(Base):
    __tablename__ = "project_revenues"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    project_name: Mapped[str] = mapped_column(Text, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
