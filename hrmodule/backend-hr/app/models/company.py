import uuid
from datetime import datetime

from sqlalchemy import Text, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # "LibertyAces", "Wingsdata"
    short_code: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)  # "LA", "WD", "HRM", "BS"
    full_name: Mapped[str] = mapped_column(Text, nullable=False)  # "LibertyAces s.r.o."
    ico: Mapped[str | None] = mapped_column(Text, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)  # Full address as single string
    contact_person: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
