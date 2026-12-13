"""Signed, short-lived identity assertions forwarded to MCP servers.

This is NOT the user's OIDC token. It's a small, self-issued ES256 JWT that
answers exactly one question for the MCP server: "who is this specific tool
call really for" — so tool code can apply its own object-level (row/record)
scoping (§3.8).

Asymmetric on purpose (T7): the orchestrator holds the private key
(MCP_IDENTITY_PRIVATE_KEY, an EC P-256 key in PEM), and a tool server only the
public key, which it fetches from GET /identity/jwks.json. A tool server can
therefore verify an identity but never mint one — a compromised or malicious
connector cannot forge calls to another connector.

Bound to one server (T4): `aud` is the URL of the MCP server the call goes to,
exactly as the agent lists it (e.g. "http://invoices-tools:8080"). A server
accepts only assertions naming itself, so it cannot replay one it received
against another server.

Travels as a transport header (see IDENTITY_HEADER), never as a tool
argument — tool arguments are LLM-controlled and could be spoofed (e.g. a
prompt injection passing a different user_id).
"""

import base64
import hashlib
import json
import time
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from config import get_settings

IDENTITY_HEADER = "X-Orchestrator-Identity"
_ALGORITHM = "ES256"
# The identity a tool LIST carries: no user is behind it, and it grants
# nothing (tools are listed, never run, with it).
LISTING_SUBJECT = "service:orchestrator"


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode()


@lru_cache(maxsize=4)
def _load(pem: str) -> tuple[ec.EllipticCurvePrivateKey, dict]:
    # A PEM passed through an environment file may carry literal "\n".
    text = pem.replace("\\n", "\n").strip()
    key = serialization.load_pem_private_key(text.encode(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("MCP_IDENTITY_PRIVATE_KEY must be an EC P-256 private key (PEM)")
    numbers = key.public_key().public_numbers()
    jwk = {"crv": "P-256", "kty": "EC", "x": _b64(numbers.x), "y": _b64(numbers.y)}
    # RFC 7638 thumbprint: a stable key id, so a server notices a new key.
    canonical = json.dumps(jwk, separators=(",", ":"), sort_keys=True).encode()
    jwk["kid"] = base64.urlsafe_b64encode(hashlib.sha256(canonical).digest()).rstrip(b"=").decode()
    jwk["alg"] = _ALGORITHM
    jwk["use"] = "sig"
    return key, jwk


def signing_key() -> tuple[ec.EllipticCurvePrivateKey, dict]:
    """The private key and its public JWK. Raises when none is configured or
    it is not an EC P-256 key — never falls back to signing nothing."""
    settings = get_settings()
    if not settings.MCP_IDENTITY_PRIVATE_KEY:
        raise RuntimeError(
            "MCP_IDENTITY_PRIVATE_KEY is not configured — cannot forward a signed "
            "identity to MCP servers. Never send an unsigned identity header."
        )
    return _load(settings.MCP_IDENTITY_PRIVATE_KEY)


def public_jwks() -> dict:
    """The public key set tool servers verify identities with."""
    _, jwk = signing_key()
    return {"keys": [jwk]}


def mint_identity_assertion(user_id: str, roles: list[str], audience: str) -> str:
    """Sign a fresh, short-lived assertion for one call to one server."""
    if not audience:
        raise ValueError("an identity assertion must name the server it is for")
    key, jwk = signing_key()
    now = int(time.time())
    claims = {
        "sub": user_id,
        "roles": roles,
        "aud": audience,
        "iat": now,
        "exp": now + get_settings().MCP_IDENTITY_TTL_SECONDS,
    }
    return jwt.encode(claims, key, algorithm=_ALGORITHM, headers={"kid": jwk["kid"]})
