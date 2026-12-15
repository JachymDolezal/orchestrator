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

from config import get_settings
from models.approvals import ApprovalRecord

log = logging.getLogger(__name__)
from core.mcp.client import mcp_client, root_cause
from core.session import Session, SessionState
from models.tool_policy import effective_risk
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

audit = logging.getLogger("audit.approval")


def audit_decision(approval: ApprovalRecord, decision: str, decided_by: str, reason: str = "") -> None:
    """One line per closed high-risk approval (R10): who asked, who decided, what."""
    audit.info("approval=%s session=%s tool=%s server=%s requester=%s decision=%s by=%s%s",
               approval.id, approval.session_id, approval.tool_name, approval.tool_server or "-",
               approval.user_id, decision, decided_by,
               f" reason={reason!r}" if reason else "")


def audit_confirmation(session: Session, request_id: str, tool_name: str, server: str,
                       decision: str, decided_by: str) -> None:
    """The medium-risk counterpart of audit_decision, in the same format (R10)."""
    audit.info("approval=%s session=%s tool=%s server=%s requester=%s decision=%s by=%s",
               request_id, session.session_id, tool_name, server or "-", session.user_id, decision, decided_by)


async def handle_tool(
    session: Session,
    tool_call_buffer: dict,
    risk_map: dict[str, str],
    store,
    mcp_urls: list[str] | None = None,
    content: str | None = None,
) -> bool:
    """
    Route a tool call to auto-execution, user confirmation, or escalation.
    `content` is text the model streamed before the call, stored with it.
    Returns True if the tool execution failed (for failure-budget tracking).
    Approval rejections are not considered failures.
    """
    call_id = tool_call_buffer["id"]
    tool_name = tool_call_buffer["name"]
    tool_args = json.loads(tool_call_buffer["arguments"] or "{}")
    # The tool is (server, name): the session's server that offers it decides
    # whose policy applies. None when no server of the session offers it.
    try:
        server = await mcp_client.tool_server(tool_name, mcp_urls)
    except LookupError:
        server = None
    # Decided now, not when the turn started: the stricter of the tool
    # server's declared tier and the administrator's (S4).
    stored = await store.tool_policies.get(server, tool_name) if server else None
    risk = effective_risk(risk_map.get(tool_name), stored)

    assistant_msg = ModelMessage(
        role=Role.assistant,
        content=content,
        tool_calls=[{
            "id": call_id,
            "type": "function",
            "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
        }],
    )
    session.messages.append(assistant_msg)
    await store.sessions.add_message(session.session_id, assistant_msg)

    sid = session.session_id
    log.info("[%s] tool=%s user=%s risk=%s args=%s", sid, tool_name, session.user_id, risk, json.dumps(tool_args)[:200])

    await session.emit(ToolCallStartedEvent(data=ToolCallStartedPayload(
        call_id=call_id, tool=tool_name, args=tool_args,
    )))

    if server is None:
        # The same answer as a forbidden tool: the model (and whoever steers
        # it) must not learn which tool names exist.
        log.warning("[%s] tool=%s user=%s BLOCKED — no server of this session offers it", sid, tool_name, session.user_id)
        await _record_tool_result(
            session, call_id, tool_name, f"Tool '{tool_name}' is not permitted for your role.", store,
        )
        return True

    if not await mcp_client.is_tool_allowed(server, tool_name, session.roles, store):
        log.warning("[%s] tool=%s user=%s BLOCKED — roles=%s not permitted", sid, tool_name, session.user_id, session.roles)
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
                    server=server,
                )
                log.info("[%s] tool=%s user=%s OK result=%s", sid, tool_name, session.user_id, str(result)[:200])
                is_error = False
            except Exception as e:
                e = root_cause(e)
                log.warning("[%s] tool=%s user=%s FAILED: %r", sid, tool_name, session.user_id, e)
                result = f"Tool '{tool_name}' failed: {e}"
                is_error = True
        elif risk == "medium":
            request_id = str(uuid.uuid4())
            log.info("[%s] tool=%s PAUSED — waiting for user confirmation (request_id=%s)", sid, tool_name, request_id)
            result, is_error = await _confirm_with_user(
                session, call_id, tool_name, tool_args, risk, request_id, mcp_urls, store, server)
            log.info("[%s] tool=%s confirmation resolved — is_error=%s", sid, tool_name, is_error)
        else:  # high
            log.info("[%s] tool=%s PAUSED — escalating to external approver", sid, tool_name)
            result, is_error = await _escalate(session, call_id, tool_name, tool_args, risk, store, mcp_urls, server)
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
    store=None,
    server: str = "",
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
    audit_confirmation(session, request_id, tool_name, server, decision,
                       outcome.get("decided_by") or session.user_id)
    await session.emit(ApprovalResolvedEvent(data=ApprovalResolvedPayload(
        request_id=request_id,
        decision=decision,
        decided_by="user",
    )))

    if decision == "rejected":
        return f"Tool '{tool_name}' was rejected by the user.", False

    return await run_approved_call(
        tool_name, tool_args, outcome.get("args"), mcp_urls,
        user_id=session.user_id, roles=session.roles, store=store, edited_by="User", server=server,
    )


def _edited_args_note(original_args: dict, used_args: dict, edited_by: str) -> str:
    """Tell the model which arguments a person changed before approving, or ""."""
    # An edit may add an argument the model did not send, or drop one.
    changed = {k: v for k, v in used_args.items() if original_args.get(k) != v}
    removed = [k for k in original_args if k not in used_args]
    if not (changed or removed):
        return ""
    original = {k: original_args[k] for k in [*changed, *removed] if k in original_args}
    used = {**changed, **{k: None for k in removed}}
    return (f"[{edited_by} edited args before approving. Original: {json.dumps(original, default=str)}. "
            f"Used: {json.dumps(used, default=str)}]\n")


async def run_approved_call(
    tool_name: str,
    tool_args: dict,
    edited_args: dict | None,
    mcp_urls: list[str] | None,
    *,
    user_id: str | None,
    roles: list[str],
    store,
    edited_by: str,
    server: str = "",
) -> tuple[str, bool]:
    """Run a call a person has approved, for the requester (user_id, roles),
    on the server it was approved for (`server`; "" = resolve it from the
    session's servers, for a request recorded before servers were).

    Shared by the medium- and high-risk paths and by the restart path of
    POST /approvals/{id}/respond, so all of them re-check the same way (R6):
    the requester must still be allowed to use the tool when it runs, not only
    when it was proposed. The policy may have changed while the call waited.
    """
    # After a restart the tool cache is empty: list the session's servers so
    # the re-check and the call can find the tool.
    if not server:
        try:
            server = await mcp_client.tool_server(tool_name, mcp_urls)
        except LookupError:
            server = ""
    elif mcp_client.declared_policy(server, tool_name) is None:
        await mcp_client.list_tools(mcp_urls)
    if not server or not await mcp_client.is_tool_allowed(server, tool_name, roles, store):
        log.warning("tool=%s user=%s DENIED after approval - no longer permitted", tool_name, user_id)
        return (f"Tool '{tool_name}' was approved, but the requester is no longer "
                f"allowed to use it, so it did not run."), True

    args = edited_args if edited_args is not None else tool_args
    try:
        result = await mcp_client.call_tool(tool_name, args, mcp_urls, user_id=user_id, roles=roles, server=server)
    except Exception as e:
        e = root_cause(e)
        log.warning("tool=%s user=%s FAILED after approval: %r", tool_name, user_id, e)
        return f"Tool '{tool_name}' failed: {e}", True
    log.info("tool=%s user=%s OK after approval result=%s", tool_name, user_id, str(result)[:200])

    # The tool has run: nothing below may turn that into a reported failure.
    return _edited_args_note(tool_args, args, edited_by) + result, False


async def _escalate(
    session: Session,
    call_id: str,
    tool_name: str,
    tool_args: dict,
    risk: str,
    store,
    mcp_urls: list[str] | None = None,
    server: str = "",
) -> tuple[str,bool]:
    """
    High-risk: persist approval request, fire webhook, suspend until
    POST /approvals/{id}/respond resolves the future.
    Restart-safe: if the server restarts, the /respond endpoint injects
    the result directly and relaunches the loop.
    """
    # mcp client should be handled better
    policy = mcp_client.declared_policy(server, tool_name)
    # TODO this has to be done via some service that maps the approval of each tool from identity provider
    if policy is None:
        log.warning("[%s] tool=%s escalation aborted - policy unknown (cache invalidated mid-turn?)",session.session_id,tool_name)
        return f"Tool '{tool_name}' is not available", True

    # The approver is set by an administrator in the policy store (R8), never
    # taken from the tool server, which could otherwise name a role its own
    # operator holds. With no approver configured nobody could ever decide,
    # so the call is denied instead of waiting forever (T6).
    stored = await store.tool_policies.get(server, tool_name)
    approver_role = stored.approver_role if stored is not None else ""
    if not approver_role:
        log.warning("[%s] tool=%s DENIED - high risk but no approver_role in the policy store",
                    session.session_id, tool_name)
        return (f"Tool '{tool_name}' needs an approver, but none is configured for it. "
                f"An administrator has to set one before it can be used."), True
    # What the approval record and the webhook carry: the tool's declared
    # policy, with the approver the administrator set.
    policy = {**policy, "approver_role": approver_role}

    approval = await store.approvals.create(
        session_id=session.session_id,
        call_id=call_id,
        tool_name=tool_name,
        tool_args=tool_args,
        risk=risk,
        approver_role=approver_role,
        tool_metadata=policy,
        user_id=session.user_id,
        roles=session.roles,
        # How long it may wait is the administrator's choice per tool.
        timeout_seconds=stored.approval_timeout,
        tool_server=server,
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

    # Suspended until POST /approvals/{id}/respond resolves the future, the
    # requester withdraws it (POST /approvals/{id}/withdraw), or it expires:
    # nobody deciding must not hold the session forever (T6). A tool whose
    # policy says it never expires waits until one of the first two.
    future = session.approval_record.future
    timeout = None
    if approval.expires_at is not None:
        timeout = max(0.0, (approval.expires_at - datetime.now(timezone.utc)).total_seconds())
    try:
        try:
            outcome: dict = await asyncio.wait_for(asyncio.shield(future), timeout)
        except asyncio.TimeoutError:
            if await store.approvals.expire(approval.id):
                outcome = expired_outcome()
                audit_decision(approval, outcome["decision"], outcome["decided_by"], outcome["reason"])
            else:
                # A decision was written just before the timeout fired; its
                # /respond call is about to resolve the future.
                outcome = await future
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
        return rejection_message(tool_name, outcome), False

    return await run_approved_call(
        tool_name, tool_args, outcome.get("patched_args"), mcp_urls,
        user_id=session.user_id, roles=session.roles, store=store, edited_by="Approver",
        server=server,
    )


def expired_outcome() -> dict:
    return {
        "decision": "time_out",
        "decided_by": "system",
        "reason": "the approval request expired before an approver decided.",
    }


def withdrawn_outcome(requester: str) -> dict:
    return {
        "decision": "withdrawn",
        "decided_by": requester,
        "reason": "the requester withdrew the request before an approver decided.",
    }


def rejection_message(tool_name: str, outcome: dict) -> str:
    if outcome.get("reason"):
        return f"Tool '{tool_name}' did not run: {outcome['reason']}"
    return f"Tool '{tool_name}' was rejected by {outcome['decided_by']}."


async def _fire_webhook(
    approval_id: str,
    session_id: str,
    tool_name: str,
    tool_args: dict,
    policy: dict,
) -> None:
    settings = get_settings()
    if not settings.WEBHOOK_URL:
        log.info("approval=%s tool=%s: no WEBHOOK_URL, the request is visible only "
                 "through GET /approvals/pending", approval_id, tool_name)
        return
    # An unsigned request could not be told apart from a forged one by the
    # receiver (R7), so none is sent. main.py refuses to start like this;
    # this guards a secret removed later.
    if not settings.WEBHOOK_SECRET:
        log.error("approval=%s tool=%s: WEBHOOK_SECRET is not set, webhook NOT sent",
                  approval_id, tool_name)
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

    sig = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body.encode(),
        hashlib.sha256,
    ).hexdigest()
    headers["X-Signature-SHA256"] = f"sha256={sig}"

    # Best effort: a failed delivery never stops the engine, the request stays
    # pending and visible through GET /approvals/pending. It is logged so an
    # operator notices approvers are not being told.
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(settings.WEBHOOK_URL, content=body, headers=headers)
        if r.status_code >= 300:
            log.warning("approval=%s webhook answered %s", approval_id, r.status_code)
    except Exception as e:
        log.warning("approval=%s webhook delivery failed: %s", approval_id, e)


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
    await store.sessions.add_message(session.session_id, msg)
