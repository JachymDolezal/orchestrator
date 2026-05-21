import uuid
from datetime import datetime

from sqlalchemy import Text, Integer, Numeric, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class TogglRawEntry(Base):
    """Aggregated Toggl time entries per email × month × company × DPP."""
    __tablename__ = "toggl_raw_entries"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    company: Mapped[str] = mapped_column(Text, nullable=False)  # WD, LA, Other
    dpp: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    total_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    total_hours: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
