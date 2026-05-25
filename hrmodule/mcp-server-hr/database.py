"""asyncpg connection pool shared across tool handlers."""

import os
import asyncpg

_pool: asyncpg.Pool | None = None


async def init_pool() -> None:
    global _pool
    url = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
    _pool = await asyncpg.create_pool(url, min_size=1, max_size=5)

    default_country = os.environ.get("DEFAULT_COUNTRY", "CZ")
    await _pool.execute(
        f"ALTER TABLE employees ALTER COLUMN addr_country SET DEFAULT '{default_country}'"
    )
    await _pool.execute(
        f"ALTER TABLE employees ALTER COLUMN tax_residence SET DEFAULT '{default_country}'"
    )


async def close_pool() -> None:
    if _pool:
        await _pool.close()


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialised — call init_pool() first")
    return _pool
