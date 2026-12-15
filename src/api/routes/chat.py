import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from core.engine.loop import Engine
from api.deps import AuthContext, get_session, get_store, owns_or_admin, require_auth, get_engine
from core.session import Session

router = APIRouter(prefix="/chat", tags=["chat"])


class MessageRequest(BaseModel):
    message: str


class ConfirmRequest(BaseModel):
    approved: bool
    args: Optional[dict] = None


@router.post("/{session_id}/message", status_code=202)
async def post_message(
    session_id: str,
    body: MessageRequest,
    store=Depends(get_store),
    engine = Depends(get_engine),
    auth: AuthContext = Depends(require_auth),
):
    session = await store.sessions.get(session_id)
    # Sessions are created only by POST /sessions, which checks the agent's
    # allowed roles; creating one here would skip that check. Same 404 for a
    # missing and a foreign session, so the ID's existence is not confirmed.
    if session is None or not owns_or_admin(session.user_id, auth):
        raise HTTPException(status_code=404, detail="Session not found.")

    if session.is_busy():
        raise HTTPException(status_code=409, detail="Agent is already running.")

    # The turn runs with the caller's current roles, so a role removed in the
    # identity provider takes effect from the next message (R1). An admin
    # posting into another user's session does not hand the admin's roles to it.
    if session.user_id == auth.user_id:
        session.roles = auth.roles

    session.agent_task = asyncio.create_task(
        engine.run(session, body.message, store)
    )
    return {"status": "accepted"}


@router.get("/{session_id}/stream")
async def get_stream(request: Request, session: Session = Depends(get_session)):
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


@router.post("/{session_id}/confirm")
async def post_confirm(
    body: ConfirmRequest,
    session: Session = Depends(get_session),
    auth: AuthContext = Depends(require_auth),
):
    if (
        session.approval_record is None
        or session.approval_record.future is None
        or session.approval_record.future.done()
        or session.approval_record.risk != "medium"
    ):
        raise HTTPException(status_code=400, detail="No pending approval.")

    session.approval_set_result({"approved": body.approved, "args": body.args, "decided_by": auth.user_id})
    return {"status": "ok"}


@router.post("/{session_id}/cancel")
async def cancel_session(session: Session = Depends(get_session), auth: AuthContext = Depends(require_auth)):
    """
    Request a light cancellation. The loop finishes the current tool call,
    then stops cleanly. The session history is preserved for follow-up messages.
    """
    if not session.is_busy():
        raise HTTPException(status_code=400, detail="Session is not running.")
    session.cancel_requested = True
    # A pending medium-risk confirmation would hold the turn until answered: cancel answers it
    # with a rejection. A high-risk request stays; the requester withdraws it.
    record = session.approval_record
    if record is not None and record.risk == "medium" and record.future is not None and not record.future.done():
        session.approval_set_result({"approved": False, "args": None, "decided_by": auth.user_id})
    return {"status": "ok"}
