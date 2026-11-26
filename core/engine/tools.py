"""Tool execution — risk checking, approval gating, result recording."""

import asyncio
from asyncio.events import get_running_loop
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timezone

import httpx

from config import Settings
from models.approvals import ApprovalRecord

log = logging.getLogger(__name__)
from core.mcp.client import mcp_client
from core.session import Session, SessionState
from models.events import (
    ApprovalRequestEvent,
    ApprovalRequestPayload,
    ApprovalResolvedEvent,
    ApprovalResolvedPayload,
    ToolCallResultEvent,
    ToolCallResultPayload,
    ToolCallStartedEvent,
    ToolCallStartedPayload,
)
from models.messages import ModelMessage, Role, ToolCallInfo

settings = Settings()


async def handle_tool(
    session: Session,
    tool_call_buffer: dict,
    risk_map: dict[str, str],
    store,
    mcp_urls: list[str] | None = None,
) -> bool:
    """
    Route a tool call to auto-execution, user confirmation, or escalation.
    Returns True if the tool execution failed (for failure-budget tracking).
    Approval rejections are not considered failures.
    """
    call_id = tool_call_buffer["id"]
    tool_name = tool_call_buffer["name"]
    tool_args = json.loads(tool_call_buffer["arguments"] or "{}")
    risk = risk_map.get(tool_name, "medium")

    assistant_msg = ModelMessage(
        role=Role.assistant,
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
        }],
    )
    session.messages.append(assistant_msg)
    await store.add_message(session.session_id, assistant_msg)

    sid = session.session_id
    log.info("[%s] tool=%s risk=%s args=%s", sid, tool_name, risk, json.dumps(tool_args)[:200])

    await session.emit(ToolCallStartedEvent(data=ToolCallStartedPayload(
        call_id=call_id, tool=tool_name, args=tool_args,
    )))

    if not await mcp_client.is_tool_allowed(tool_name, session.roles, store):
        log.warning("[%s] tool=%s BLOCKED — roles=%s not permitted", sid, tool_name, session.roles)
        await _record_tool_result(
            session, call_id, tool_name,
            f"Tool '{tool_name}' is not permitted for your role.", store,
        )
        return True

    # TODO: rework this because the risk can be different based on some functionality and we want it to be more modular
    # Refactor this try except to better handle failures

    try:
        if risk == "low":
            try:
                result = await mcp_client.call_tool(
                    tool_name, tool_args, mcp_urls, user_id=session.user_id, roles=session.roles,
                )
                log.info("[%s] tool=%s OK result=%s", sid, tool_name, str(result)[:200])
                is_error = False
            except Exception as e:
                log.warning("[%s] tool=%s FAILED: %s", sid, tool_name, e)
                result = f"Tool '{tool_name}' failed: {e}"
                is_error = True
        elif risk == "medium":
            request_id = str(uuid.uuid4())
            log.info("[%s] tool=%s PAUSED — waiting for user confirmation (request_id=%s)", sid, tool_name, request_id)
            result, is_error = await _confirm_with_user(session, call_id, tool_name, tool_args, risk, request_id, mcp_urls)
            log.info("[%s] tool=%s confirmation resolved — is_error=%s", sid, tool_name, is_error)
        else:  # high
            log.info("[%s] tool=%s PAUSED — escalating to external approver", sid, tool_name)
            result, is_error = await _escalate(session, call_id, tool_name, tool_args, risk, store, mcp_urls)
            log.info("[%s] tool=%s escalation resolved — is_error=%s", sid, tool_name, is_error)
    except Exception as e:
        log.warning("[%s] tool=%s failed to execute - cleaning up", sid, tool_name, exc_info=True)
        session.set_state(SessionState.active)
        if session.approval_record:
            session.approval_record = None
        session.pending_tool_call = None
        await _record_tool_result(
            session,
            call_id,
            tool_name,
            f"Tool {tool_name} was interrupted by an internal error; it is unknown whether it executed.",
            store
        )
        return True

    await _record_tool_result(session, call_id, tool_name, result, store)
    return is_error


async def _confirm_with_user(
    session: Session,
    call_id: str,
    tool_name: str,
    tool_args: dict,
    risk: str,
    request_id: str,
    mcp_urls: list[str] | None = None,
) -> tuple[str, bool]:
    """Medium-risk: pause and wait for the same user via POST /confirm."""
    session.pending_tool_call = ToolCallInfo(call_id=call_id, tool=tool_name, args=tool_args)
    # Always a fresh record: POST /chat/{id}/confirm resolves exactly this one,
    # and a leftover from an earlier call must never answer this call.
    session.create_approval_future(
        request_id=request_id,
        risk=risk,
        future=asyncio.get_running_loop().create_future())
    session.set_state(SessionState.awaiting_user_confirmation)

    await session.emit(ApprovalRequestEvent(data=ApprovalRequestPayload(
        request_id=request_id,
        tool=tool_name,
        args=tool_args,
        call_id=call_id,
        risk=risk,
        approver_role="user",
    )))

    # Suspended until POST /chat/{id}/confirm resolves the future.
    try:
        outcome: dict = await session.approval_record.future
    finally:
        session.approval_record = None

    session.pending_tool_call = None
    session.set_state(SessionState.active)

    decision = "approved" if outcome["approved"] else "rejected"
    await session.emit(ApprovalResolvedEvent(data=ApprovalResolvedPayload(
        request_id=request_id,
        decision=decision,
        decided_by="user",
    )))

    if decision == "rejected":
        return f"Tool '{tool_name}' was rejected by the user.", False


    args = outcome["args"] if outcome.get("args") is not None else tool_args
    try:
        result = await mcp_client.call_tool(
            tool_name, args, mcp_urls, user_id=session.user_id, roles=session.roles,
        )
    except Exception as e:
        return f"Tool '{tool_name}' failed: {e}", True

    # The tool has run: nothing below may turn that into a reported failure.
    if outcome.get("args") is not None:
        # An edit may add an argument the model did not send, or drop one.
        changed = {k: v for k, v in args.items() if tool_args.get(k) != v}
        removed = [k for k in tool_args if k not in args]
        if changed or removed:
            original = {k: tool_args[k] for k in [*changed, *removed] if k in tool_args}
            used = {**changed, **{k: None for k in removed}}
            note = (f"[User edited args before approving. Original: {json.dumps(original, default=str)}. "
                    f"Used: {json.dumps(used, default=str)}]\n")
            result = note + result
    return result, False


async def _escalate(
    session: Session,
    call_id: str,
    tool_name: str,
    tool_args: dict,
    risk: str,
    store,
    mcp_urls: list[str] | None = None,
) -> tuple[str,bool]:
    """
    High-risk: persist approval request, fire webhook, suspend until
    POST /approvals/{id}/respond resolves the future.
    Restart-safe: if the server restarts, the /respond endpoint injects
    the result directly and relaunches the loop.
    """
    # mcp client should be handled better
    policy = mcp_client.get_tool_policy(tool_name)
    # TODO this has to be done via some service that maps the approval of each tool from identity provider
    if policy is None:
        log.warning("[%s] tool=%s escalation aborted - policy unknown (cache invalidated mid-turn?)",session.session_id,tool_name)
        return f"Tool '{tool_name}' is not available", True

    # The approver is set by an administrator in the policy store (R8), never
    # taken from the tool server, which could otherwise name a role its own
    # operator holds. With no approver configured nobody could ever decide,
    # so the call is denied instead of waiting forever (T6).
    stored = await store.get_tool_role_policy(tool_name)
    approver_role = stored.approver_role if stored is not None else ""
    if not approver_role:
        log.warning("[%s] tool=%s DENIED - high risk but no approver_role in the policy store",
                    session.session_id, tool_name)
        return (f"Tool '{tool_name}' needs an approver, but none is configured for it. "
                f"An administrator has to set one before it can be used."), True
    # What the approval record and the webhook carry: the tool's declared
    # policy, with the approver the administrator set.
    policy = {**policy, "approver_role": approver_role}

    approval = await store.create_approval(
        session_id=session.session_id,
        call_id=call_id,
        tool_name=tool_name,
        tool_args=tool_args,
        risk=risk,
        approver_role=approver_role,
        tool_metadata=policy,
        user_id=session.user_id,
        roles=session.roles,
    )

    session.pending_tool_call = ToolCallInfo(call_id=call_id, tool=tool_name, args=tool_args)
    session.pending_approval_id = approval.id
    # Always a fresh record: POST /approvals/{id}/respond resolves it only when
    # its request_id is this approval's id.
    session.create_approval_future(
        request_id=approval.id,
        risk=risk,
        future=asyncio.get_running_loop().create_future()
    )
    session.set_state(SessionState.awaiting_escalation_approval)

    await session.emit(ApprovalRequestEvent(data=ApprovalRequestPayload(
        request_id=approval.id,
        tool=tool_name,
        args=tool_args,
        call_id=call_id,
        risk=risk,
        approver_role=approver_role,
    )))

    asyncio.create_task(_fire_webhook(
        approval.id, session.session_id, tool_name, tool_args, policy,
    ))

    # Suspended until POST /approvals/{id}/respond resolves the future.
    try:
        outcome: dict = await session.approval_record.future
    finally:
        session.approval_record = None
    session.pending_tool_call = None
    session.pending_approval_id = None
    session.set_state(SessionState.active)

    await session.emit(ApprovalResolvedEvent(data=ApprovalResolvedPayload(
        request_id=approval.id,
        decision=outcome["decision"],
        decided_by=outcome["decided_by"],
    )))

    if outcome["decision"] != "approved":
        return f"Tool '{tool_name}' was rejected by {outcome['decided_by']}.", False

    args = outcome.get("patched_args") or tool_args
    try:
        return await mcp_client.call_tool(
            tool_name, args, mcp_urls, user_id=session.user_id, roles=session.roles), False
    except Exception as e:
        return f"Tool '{tool_name}' failed: {e}", True


async def _fire_webhook(
    approval_id: str,
    session_id: str,
    tool_name: str,
    tool_args: dict,
    policy: dict,
) -> None:
    #TODO: this should cause a log not simple return
    if not settings.WEBHOOK_URL:
        return

    payload = {
        "approval_id": approval_id,
        "session_id": session_id,
        "tool": tool_name,
        "args": tool_args,
        # Top-level fields for convenience — the full policy dict is also included
        "risk": policy.get("risk", "high"),
        "approver_role": policy.get("approver_role", ""),
        "policy": policy,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    body = json.dumps(payload)
    headers = {"Content-Type": "application/json"}

    if settings.WEBHOOK_SECRET:
        sig = hmac.new(
            settings.WEBHOOK_SECRET.encode(),
            body.encode(),
            hashlib.sha256,
        ).hexdigest()
        headers["X-Signature-SHA256"] = f"sha256={sig}"

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(settings.WEBHOOK_URL, content=body, headers=headers)
    except Exception:
        pass  # webhook is best-effort; never crash the engine


async def _record_tool_result(
    session: Session,
    call_id: str,
    tool_name: str,
    result: str,
    store,
) -> None:
    await session.emit(ToolCallResultEvent(data=ToolCallResultPayload(
        call_id=call_id, tool=tool_name, result=result,
    )))
    msg = ModelMessage(role=Role.tool, content=result, tool_call_id=call_id)
    session.messages.append(msg)
    await store.add_message(session.session_id, msg)
