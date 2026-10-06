"""Signed, short-lived identity assertions forwarded to MCP servers.

This is NOT the user's OIDC token. It's a small, self-issued HS256 JWT that
answers exactly one question for the MCP server: "who is this specific tool
call really for" — so tool code can apply its own object-level (row/record)
scoping (§3.8). Verified by the MCP server against a secret shared out of
band via deployment config (MCP_IDENTITY_SECRET on both sides), never
trusted as a bare unsigned field.

Travels as a transport header (see IDENTITY_HEADER), never as a tool
argument — tool arguments are LLM-controlled and could be spoofed (e.g. a
prompt injection passing a different user_id).
"""

import time

import jwt

from config import Settings

settings = Settings()

IDENTITY_HEADER = "X-Orchestrator-Identity"
_ALGORITHM = "HS256"


def mint_identity_assertion(user_id: str, roles: list[str]) -> str:
    """Sign a fresh, short-lived assertion for one tool call."""
    if not settings.MCP_IDENTITY_SECRET:
        raise RuntimeError(
            "MCP_IDENTITY_SECRET is not configured — cannot forward a signed "
            "identity to MCP servers. Never send an unsigned identity header."
        )
    now = int(time.time())
    claims = {
        "sub": user_id,
        "roles": roles,
        "iat": now,
        "exp": now + settings.MCP_IDENTITY_TTL_SECONDS,
    }
    return jwt.encode(claims, settings.MCP_IDENTITY_SECRET, algorithm=_ALGORITHM)
