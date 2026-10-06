"""Verifies the orchestrator's signed identity assertion (§3.9).

Self-contained on purpose: a real MCP server is a separate deployed service
and can't import orchestrator internals (see CLAUDE.md, "MCP tools cannot
import from the app's backend internals"). Copy this pattern into your own
MCP server rather than importing it from here.

Must agree with core/mcp/identity.py on: header name, algorithm, and secret
(MCP_IDENTITY_SECRET — set to the same value on both sides, out of band).
"""

import os

import jwt

from dotenv import load_dotenv

load_dotenv()

IDENTITY_HEADER = "x-orchestrator-identity"  # Starlette lowercases header names
_SECRET = os.environ.get("MCP_IDENTITY_SECRET", "")
_ALGORITHM = "HS256"


class IdentityError(Exception):
    pass


def caller_identity(ctx) -> tuple[str, list[str]]:
    """Extract and verify (user_id, roles) from the forwarded assertion.

    `ctx` is the FastMCP Context injected into a tool function. Raises
    IdentityError if the assertion is missing, expired, or doesn't verify
    against our secret — callers should treat that as "no identity," not
    fall back to trusting the call anyway.
    """
    if not _SECRET:
        raise IdentityError("MCP_IDENTITY_SECRET not configured on this server")

    req = ctx.request_context.request
    token = req.headers.get(IDENTITY_HEADER) if req is not None else None
    if not token:
        raise IdentityError("missing identity assertion")

    try:
        claims = jwt.decode(token, _SECRET, algorithms=[_ALGORITHM])
    except jwt.PyJWTError as e:
        raise IdentityError(f"invalid identity assertion: {e}")

    return claims.get("sub", ""), claims.get("roles", [])
