"""AI Chat endpoint — proxies conversation to Claude API with database tools."""

from pydantic import BaseModel
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.routers.internal import router
from app.ai_chat import chat, MODEL
from app.models.chat_log import ChatLog


class ChatRequest(BaseModel):
    messages: list[dict]
    session_id: str | None = None


class ChatResponse(BaseModel):
    role: str
    content: str


@router.post("/hr/ai/chat", response_model=ChatResponse)
async def ai_chat(data: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Send a conversation to Claude and get a response. Claude can query the DB via tools."""
    result = await chat(data.messages, db)

    # Log only the last Q&A pair (not entire conversation history)
    try:
        # Find the last user message
        last_user_msg = ""
        for m in reversed(data.messages):
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                last_user_msg = m["content"]
                break
        qa_pair = [
            {"role": "user", "content": last_user_msg},
            {"role": "assistant", "content": result["content"]},
        ]
        db.add(ChatLog(
            messages=qa_pair,
            session_id=data.session_id,
            tools_used=result.get("tools_used", []),
            errors=result.get("errors", []),
            tool_details=result.get("tool_details", []),
            model=MODEL,
            duration_ms=result.get("duration_ms", 0),
            input_tokens=result.get("input_tokens", 0),
            output_tokens=result.get("output_tokens", 0),
        ))
        await db.commit()
    except Exception:
        pass  # don't fail the chat if logging fails

    return ChatResponse(role=result["role"], content=result["content"])


@router.get("/hr/ai/chat-sessions")
async def list_chat_sessions(db: AsyncSession = Depends(get_db)):
    """List chat sessions grouped by session_id."""
    from sqlalchemy import select
    result = await db.execute(
        select(ChatLog).order_by(ChatLog.created_at)
    )
    logs = result.scalars().all()

    sessions: dict[str, dict] = {}
    for log in logs:
        sid = log.session_id or "no-session"
        if sid not in sessions:
            first_question = ""
            if isinstance(log.messages, list):
                for m in log.messages:
                    if m.get("role") == "user" and isinstance(m.get("content"), str):
                        first_question = m["content"][:80]
                        break
            sessions[sid] = {
                "session_id": sid,
                "title": first_question or "Untitled",
                "started_at": log.created_at.isoformat(),
                "last_at": log.created_at.isoformat(),
                "qa_count": 0,
                "total_tokens": 0,
                "total_errors": 0,
                "tools_used": [],
            }
        s = sessions[sid]
        s["last_at"] = log.created_at.isoformat()
        s["qa_count"] += 1
        s["total_tokens"] += (log.input_tokens or 0) + (log.output_tokens or 0)
        s["total_errors"] += len(log.errors) if log.errors else 0
        s["tools_used"].extend(log.tools_used or [])

    # Deduplicate tools
    for s in sessions.values():
        s["tools_used"] = sorted(set(s["tools_used"]))

    return sorted(sessions.values(), key=lambda x: x["started_at"], reverse=True)


@router.get("/hr/ai/chat-logs")
async def list_chat_logs(session_id: str | None = None, db: AsyncSession = Depends(get_db)):
    """List chat logs for admin review. Optionally filter by session_id."""
    from sqlalchemy import select
    q = select(ChatLog)
    if session_id:
        q = q.where(ChatLog.session_id == session_id)
    q = q.order_by(ChatLog.created_at.desc()).limit(200)
    result = await db.execute(q)
    logs = result.scalars().all()
    return [{
        "id": log.id,
        "created_at": log.created_at.isoformat(),
        "model": log.model,
        "duration_ms": log.duration_ms,
        "input_tokens": log.input_tokens,
        "output_tokens": log.output_tokens,
        "tools_used": log.tools_used,
        "errors": log.errors if log.errors else [],
        "message_count": len(log.messages) if isinstance(log.messages, list) else 0,
        "preview": next((m["content"][:100] for m in (log.messages if isinstance(log.messages, list) else []) if m.get("role") == "user"), ""),
    } for log in logs]


@router.get("/hr/ai/chat-logs/{log_id}")
async def get_chat_log(log_id: str, db: AsyncSession = Depends(get_db)):
    """Get full chat log detail."""
    from sqlalchemy import select
    from fastapi import HTTPException
    result = await db.execute(select(ChatLog).where(ChatLog.id == log_id))
    log = result.scalar_one_or_none()
    if not log:
        raise HTTPException(status_code=404, detail="Log not found")
    return {
        "id": log.id,
        "created_at": log.created_at.isoformat(),
        "model": log.model,
        "duration_ms": log.duration_ms,
        "input_tokens": log.input_tokens,
        "output_tokens": log.output_tokens,
        "tools_used": log.tools_used,
        "errors": log.errors if log.errors else [],
        "tool_details": log.tool_details if log.tool_details else [],
        "messages": log.messages,
    }


@router.get("/hr/ai/chat-logs-export")
async def export_chat_logs(db: AsyncSession = Depends(get_db)):
    """Export all chat logs as TXT for analysis."""
    from sqlalchemy import select
    from fastapi.responses import Response

    result = await db.execute(select(ChatLog).order_by(ChatLog.created_at))
    logs = result.scalars().all()

    lines = []
    for log in logs:
        lines.append(f"{'='*80}")
        lines.append(f"ID: {log.id}")
        lines.append(f"Date: {log.created_at.isoformat()}")
        lines.append(f"Model: {log.model}")
        lines.append(f"Duration: {log.duration_ms}ms")
        lines.append(f"Tokens: {log.input_tokens} in / {log.output_tokens} out ({log.input_tokens + log.output_tokens} total)")
        lines.append(f"Tools used: {', '.join(log.tools_used) if log.tools_used else 'none'}")
        if log.errors:
            lines.append(f"Errors: {'; '.join(log.errors)}")
        if log.tool_details:
            for td in log.tool_details:
                lines.append(f"  Tool: {td.get('name', '?')} | Input: {json.dumps(td.get('input', {}), ensure_ascii=False)}")
                lines.append(f"  Output: {td.get('output_preview', '')}")
                if td.get('error'):
                    lines.append(f"  ERROR: {td['error']}")
        lines.append(f"")

        if isinstance(log.messages, list):
            for m in log.messages:
                role = m.get("role", "?").upper()
                content = m.get("content", "")
                if isinstance(content, str):
                    lines.append(f"[{role}]")
                    lines.append(content)
                    lines.append("")
                elif isinstance(content, list):
                    for block in content:
                        if block.get("type") == "tool_use":
                            lines.append(f"[TOOL CALL] {block.get('name', '?')}({json.dumps(block.get('input', {}), ensure_ascii=False)})")
                            lines.append("")
                        elif block.get("type") == "tool_result":
                            result_text = block.get("content", "")
                            lines.append(f"[TOOL RESULT] {result_text[:500]}")
                            lines.append("")
                        elif block.get("type") == "text":
                            lines.append(f"[{role}]")
                            lines.append(block.get("text", ""))
                            lines.append("")

        lines.append("")

    import json
    content = "\n".join(lines)
    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=chat-logs-export.txt"},
    )
