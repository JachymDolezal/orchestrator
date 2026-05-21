import os

import sqlalchemy
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


def get_database_url() -> str:
    pg_host = os.environ.get("POSTGRES_HOST", "localhost")
    pg_user = os.environ.get("POSTGRES_USER", "admin")
    pg_password = os.environ.get("POSTGRES_PASSWORD", "")
    pg_db = os.environ.get("POSTGRES_DB", "postgres")
    pg_port = os.environ.get("POSTGRES_PORT", "5432")
    return f"postgresql+asyncpg://{pg_user}:{pg_password}@{pg_host}:{pg_port}/{pg_db}"


engine = create_async_engine(get_database_url(), pool_size=5, max_overflow=0)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def init_db():
    from app import models  # noqa: F401 — ensure models are registered

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # One-time migrations for columns added after initial deployment
    async with engine.begin() as conn:
        await _add_column_if_missing(conn, "contracts", "hourly_rate", "NUMERIC(10,2)")
        await _add_column_if_missing(conn, "contracts", "monthly_rate", "NUMERIC(12,2)")
        await _add_column_if_missing(conn, "contracts", "rate_currency", "TEXT")

        # Relax NOT NULL constraints for fields that are optional in real-world HR data
        for col in (
            "birth_date", "birth_number", "personal_id_type", "personal_id_number",
            "email_work", "phone_work", "hire_date", "department", "position",
            "employment_type", "bank_account", "health_insurer_code",
            "health_insurer_valid_from",
            "addr_street", "addr_city", "addr_zip",
        ):
            await _drop_not_null_if_needed(conn, "employees", col)
        for col in ("contract_type", "valid_from"):
            await _drop_not_null_if_needed(conn, "contracts", col)
        await _add_column_if_missing(conn, "contracts", "employer", "TEXT")
        await _add_column_if_missing(conn, "payroll_records", "hours", "NUMERIC(10,2)")
        await _add_column_if_missing(conn, "payroll_records", "hourly_rate", "NUMERIC(10,2)")
        await _add_column_if_missing(conn, "payroll_records", "company", "TEXT")
        await _add_column_if_missing(conn, "payroll_records", "contract_type", "TEXT")

        await _add_column_if_missing(conn, "employee_documents", "contract_id", "TEXT REFERENCES contracts(contract_id)")

        # Extended employee fields (onboarding)
        for col in ("title", "birth_place", "work_addr_street", "work_addr_city", "work_addr_zip", "ico", "epc", "iban", "swift", "discord_name"):
            await _add_column_if_missing(conn, "employees", col, "TEXT")

        await _add_column_if_missing(conn, "contracts", "parent_contract_id", "TEXT REFERENCES contracts(contract_id)")
        await _add_column_if_missing(conn, "onboarding_candidates", "internal_data", "JSONB")

        # Companies table — ensure all columns exist
        for col in ("name", "full_name", "ico", "address", "contact_person", "short_code"):
            await _add_column_if_missing(conn, "companies", col, "TEXT")
        await _add_column_if_missing(conn, "companies", "contact_email", "TEXT")
        await _add_column_if_missing(conn, "companies", "contact_phone", "TEXT")
        await _add_column_if_missing(conn, "companies", "is_active", "BOOLEAN DEFAULT TRUE")
        await _add_column_if_missing(conn, "companies", "created_at", "TIMESTAMPTZ DEFAULT NOW()")
        # Drop stale 'data' column if present
        result = await conn.execute(
            sqlalchemy.text("SELECT 1 FROM information_schema.columns WHERE table_name = 'companies' AND column_name = 'data'")
        )
        if result.fetchone():
            await conn.execute(sqlalchemy.text("ALTER TABLE companies DROP COLUMN data"))

        await _add_column_if_missing(conn, "chat_logs", "input_tokens", "INTEGER DEFAULT 0")
        await _add_column_if_missing(conn, "chat_logs", "output_tokens", "INTEGER DEFAULT 0")
        await _add_column_if_missing(conn, "chat_logs", "errors", "JSONB DEFAULT '[]'::jsonb")
        await _add_column_if_missing(conn, "chat_logs", "tool_details", "JSONB DEFAULT '[]'::jsonb")
        await _add_column_if_missing(conn, "chat_logs", "session_id", "TEXT")

        # Migrate employee_project_hours: add period_date if missing
        await _migrate_project_hours_daily(conn)


async def _migrate_project_hours_daily(conn):
    """Drop and recreate project_hours table if it lacks period_date column."""
    result = await conn.execute(
        sqlalchemy.text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'employee_project_hours' AND column_name = 'period_date'"
        )
    )
    if not result.fetchone():
        # Table exists but without period_date — drop and recreate
        try:
            await conn.execute(sqlalchemy.text("DROP TABLE IF EXISTS employee_project_hours"))
        except Exception:
            pass
        from app.database import Base
        await conn.run_sync(Base.metadata.create_all)


async def _drop_not_null_if_needed(conn, table: str, column: str):
    """Drop NOT NULL constraint from a column if it currently has one."""
    result = await conn.execute(
        sqlalchemy.text(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    )
    row = result.fetchone()
    if row and row[0] == "NO":
        await conn.execute(
            sqlalchemy.text(f"ALTER TABLE {table} ALTER COLUMN {column} DROP NOT NULL")
        )


async def _add_column_if_missing(conn, table: str, column: str, col_type: str):
    result = await conn.execute(
        sqlalchemy.text(
            "SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    )
    if not result.fetchone():
        await conn.execute(sqlalchemy.text(f'ALTER TABLE {table} ADD COLUMN {column} {col_type}'))


async def shutdown_db():
    await engine.dispose()


async def get_db() -> AsyncSession:
    async with async_session() as session:
        yield session
