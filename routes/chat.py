import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import agentic_engine
from config import Settings
from session import Session

settings = Settings()
router = APIRouter(prefix="/chat")


# --- Auth dependency ---

async def require_auth(authorization: Optional[str] = Header(None)) -> None:
    if authorization != f"Bearer {settings.API_KEY}":
        raise HTTPException(status_code=401, detail="Unauthorized")


# --- Request/response bodies ---

class MessageRequest(BaseModel):
    message: str


class ConfirmRequest(BaseModel):
    approved: bool
    args: Optional[dict] = None  # optional patched args from the client


# --- Helper ---

def get_session(request: Request) -> Session:
    # Single session for MVP — session_id path param is accepted but ignored
    return request.app.state.session


# --- Routes ---

@router.post("/{session_id}/message", status_code=202, dependencies=[Depends(require_auth)])
async def post_message(session_id: str, body: MessageRequest, request: Request):
    session = get_session(request)

    if session.is_busy():
        raise HTTPException(status_code=409, detail="Agent is already running.")

    session.agent_task = asyncio.create_task(
        agentic_engine.run(session, body.message)
    )
    return {"status": "accepted"}


@router.get("/{session_id}/stream", dependencies=[Depends(require_auth)])
async def get_stream(session_id: str, request: Request):
    session = get_session(request)
    last_event_id = request.headers.get("last-event-id")
    q = session.subscribe()

    async def generator():
        try:
            # Replay missed events on reconnect
            if last_event_id:
                for event in session.events_since(last_event_id):
                    yield event.to_sse()

            # Stream live events
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(q.get(), timeout=30)
                    yield event.to_sse()
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            session.unsubscribe(q)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{session_id}/confirm", dependencies=[Depends(require_auth)])
async def post_confirm(session_id: str, body: ConfirmRequest, request: Request):
    session = get_session(request)

    if session.approval_future is None or session.approval_future.done():
        raise HTTPException(status_code=400, detail="No pending approval.")

    session.approval_future.set_result({
        "approved": body.approved,
        "args": body.args,
    })
    return {"status": "ok"}
