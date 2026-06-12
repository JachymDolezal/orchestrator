"""
Docs endpoints — serve integration guides as structured JSON so a Claude agent
with only orchestrator API access can discover how to wire up a frontend or
write a system prompt.

All endpoints require Bearer auth (same key as the rest of the API).
"""

import pathlib
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from api.deps import require_auth

router = APIRouter(prefix="/docs", tags=["docs"])

_ROOT = pathlib.Path(__file__).parent.parent.parent  # repo root

_DOCS: dict[str, dict] = {
    "integration": {
        "name": "integration",
        "title": "Orchestrator Integration Guide",
        "description": (
            "Complete guide for integrating the orchestrator into a frontend app: "
            "MCP server setup, React chat component, agent registration, "
            "SSE event reference, approval flow, and session management."
        ),
        "path": _ROOT / "CLAUDE.md",
    },
    "system-prompt": {
        "name": "system-prompt",
        "title": "System Prompt Writing Guide",
        "description": (
            "How to write an effective agent system prompt: what the orchestrator "
            "handles automatically, tool usage rules, error handling patterns, "
            "and a worked example."
        ),
        "path": _ROOT / "docs" / "system-prompt-guide.md",
    },
    "ui-components": {
        "name": "ui-components",
        "title": "UI Components Specification",
        "description": (
            "Shared React component spec: ApprovalCard, ToolCallBadge, markdown "
            "renderer, SSE streaming hook. Use these instead of building your own."
        ),
        "path": _ROOT / "docs" / "ui-components-spec.md",
    },
}


@router.get("", dependencies=[Depends(require_auth)])
async def list_docs():
    """Index of available integration docs."""
    return {
        "docs": [
            {
                "name": d["name"],
                "title": d["title"],
                "description": d["description"],
                "url": f"/docs/{d['name']}",
            }
            for d in _DOCS.values()
        ]
    }


@router.get("/{name}", dependencies=[Depends(require_auth)])
async def get_doc(name: str, format: str = "json"):
    """
    Return an integration doc by name.

    - `name`: one of `integration`, `system-prompt`, `ui-components`
    - `format`: `json` (default) returns `{name, title, description, content}`;
                `md` returns the raw markdown as `text/markdown`
    """
    entry = _DOCS.get(name)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"Doc '{name}' not found. Available: {list(_DOCS.keys())}",
        )

    try:
        content = entry["path"].read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail=f"Doc file missing on server: {entry['path'].name}")

    if format == "md":
        return PlainTextResponse(content, media_type="text/markdown; charset=utf-8")

    return {
        "name": entry["name"],
        "title": entry["title"],
        "description": entry["description"],
        "content": content,
    }
