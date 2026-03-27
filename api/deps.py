"""Shared FastAPI dependencies — auth and session resolution."""

from typing import Optional

from fastapi import Header, HTTPException, Request

from config import Settings
from core.session import Session

settings = Settings()


async def require_auth(authorization: Optional[str] = Header(None)) -> None:
    if authorization != f"Bearer {settings.API_KEY}":
        raise HTTPException(status_code=401, detail="Unauthorized")


def get_session(request: Request) -> Session:
    # Single session for MVP — session_id path param is accepted but ignored.
    # Replace with a proper session store when persistence is added.
    return request.app.state.session
