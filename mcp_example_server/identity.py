"""Verifies the orchestrator's signed identity assertion (§3.9).

Self-contained on purpose: a real MCP server is a separate deployed service
and can't import orchestrator internals (see CLAUDE.md, "MCP tools cannot
import from the app's backend internals"). Copy this pattern into your own
MCP server rather than importing it from here.

Must agree with core/mcp/identity.py on: header name, algorithm (ES256) and
audience. The server holds no secret: it fetches the orchestrator's public key
from ORCHESTRATOR_URL/identity/jwks.json, and accepts only assertions whose
`aud` is its own URL (MCP_SELF_URL, exactly as the agent lists it).
"""

import os

import jwt
from dotenv import load_dotenv
from jwt import PyJWKClient

load_dotenv()

IDENTITY_HEADER = "x-orchestrator-identity"  # Starlette lowercases header names
_ORCHESTRATOR_URL = os.environ.get("ORCHESTRATOR_URL", "http://localhost:8000").rstrip("/")
_SELF_URL = os.environ.get("MCP_SELF_URL", "http://localhost:8001")
_ALGORITHM = "ES256"
_keys = PyJWKClient(f"{_ORCHESTRATOR_URL}/identity/jwks.json")


class IdentityError(Exception):
    pass


def caller_identity(ctx) -> tuple[str, list[str]]:
    """Extract and verify (user_id, roles) from the forwarded assertion.

    `ctx` is the FastMCP Context injected into a tool function. Raises
    IdentityError if the assertion is missing, expired, for another server,
    or doesn't verify against the orchestrator's public key — callers should
    treat that as "no identity," not fall back to trusting the call anyway.
    """
    req = ctx.request_context.request
    token = req.headers.get(IDENTITY_HEADER) if req is not None else None
    if not token:
        raise IdentityError("missing identity assertion")

    try:
        key = _keys.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=[_ALGORITHM], audience=_SELF_URL,
                            options={"require": ["exp", "iat", "sub", "aud"]})
    except jwt.PyJWTError as e:
        raise IdentityError(f"invalid identity assertion: {e}")

    return claims.get("sub", ""), claims.get("roles", [])
