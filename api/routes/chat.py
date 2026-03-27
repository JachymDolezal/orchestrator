import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import core.engine.loop as engine
from api.deps import get_session, require_auth
from core.session import Session

router = APIRouter(prefix="/chat", tags=["chat"])


# ── Request bodies ────────────────────────────────────────────────────────────

class MessageRequest(BaseModel):
    message: str


class ConfirmRequest(BaseModel):
    approved: bool
    args: Optional[dict] = None  # optional patched tool args


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/{session_id}/message", status_code=202, dependencies=[Depends(require_auth)])
async def post_message(session_id: str, body: MessageRequest, request: Request):
    session: Session = get_session(request)

    if session.is_busy():
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="Agent is already running.")

    session.agent_task = asyncio.create_task(engine.run(session, body.message))
    return {"status": "accepted"}


@router.get("/{session_id}/stream", dependencies=[Depends(require_auth)])
async def get_stream(session_id: str, request: Request):
    session: Session = get_session(request)
    last_event_id = request.headers.get("last-event-id")
    q = session.subscribe()

    async def generator():
        try:
            if last_event_id:
                for event in session.events_since(last_event_id):
                    yield event.to_sse()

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
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{session_id}/confirm", dependencies=[Depends(require_auth)])
async def post_confirm(session_id: str, body: ConfirmRequest, request: Request):
    session: Session = get_session(request)

    if session.approval_future is None or session.approval_future.done():
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="No pending approval.")

    session.approval_future.set_result({"approved": body.approved, "args": body.args})
    return {"status": "ok"}
