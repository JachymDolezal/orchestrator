"""OIDC token verification — provider-agnostic, resource-server side.

The orchestrator never performs a login flow — that's the frontend's job as
the OAuth client (Authorization Code + PKCE against Keycloak or another OIDC
provider). This module only proves one thing about an incoming bearer token:
was it signed by the configured issuer, for this audience (when
OIDC_AUDIENCE is set), and is it still valid. Nothing here is Keycloak-specific; it only relies on standard OIDC
discovery + JWKS, so swapping providers later is a config change, not a
rewrite.
"""

import asyncio
import logging

import httpx
import jwt
from jwt import PyJWKClient

from config import Settings

log = logging.getLogger(__name__)
settings = Settings()

# Pinned explicitly — never let a token's own `alg` header decide how it's
# verified. Honoring an attacker-supplied `alg` (e.g. "none", or switching to
# an HMAC algorithm and "signing" with our own public key) is the classic JWT
# verification vulnerability.
_ALGORITHMS = ["RS256"]

_jwks_client: PyJWKClient | None = None
_init_lock = asyncio.Lock()


class AuthError(Exception):
    """Any token verification failure. Callers should respond 401 and log
    the detail server-side — the reason should not be echoed to the client."""


async def _discover_jwks_uri() -> str:
    discovery_url = f"{settings.OIDC_ISSUER_URL.rstrip('/')}/.well-known/openid-configuration"
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(discovery_url)
        resp.raise_for_status()
        jwks_uri = resp.json().get("jwks_uri")
    if not jwks_uri:
        raise AuthError(f"OIDC discovery document at {discovery_url} has no jwks_uri")
    return jwks_uri


async def _get_jwks_client() -> PyJWKClient:
    """Lazily build the JWKS client from the discovered jwks_uri, once.

    PyJWKClient itself handles per-key caching and refetches automatically
    when it sees an unknown `kid` (e.g. after the issuer rotates its signing
    key) — no need to hand-roll that caching/refresh logic here.
    """
    global _jwks_client
    if _jwks_client is not None:
        return _jwks_client
    async with _init_lock:
        if _jwks_client is None:  # re-check: another request may have won the race
            jwks_uri = await _discover_jwks_uri()
            _jwks_client = PyJWKClient(jwks_uri, cache_keys=True)
    return _jwks_client


def _verify_sync(token: str, jwks_client: PyJWKClient) -> dict:
    """The actual crypto + claim checks. Synchronous (PyJWT/PyJWKClient are
    sync libraries) — run via asyncio.to_thread so a JWKS cache-miss fetch
    doesn't block the event loop."""
    signing_key = jwks_client.get_signing_key_from_jwt(token)
    audience = settings.OIDC_AUDIENCE or None
    return jwt.decode(
        token,
        key=signing_key.key,
        algorithms=_ALGORITHMS,
        audience=audience,
        issuer=settings.OIDC_ISSUER_URL,
        # PyJWT rejects a token that carries `aud` when no audience is given,
        # so skipping the check has to be explicit.
        options={"verify_aud": audience is not None},
    )


async def verify_token(token: str) -> dict:
    """Verify a bearer access token and return its validated claims.

    Checks signature (against the issuer's current JWKS), `exp`, `nbf`,
    `iss` (must equal OIDC_ISSUER_URL exactly), and `aud` (must include
    OIDC_AUDIENCE) — confirming this token was actually issued for this API,
    not just issued by the same realm for some other app.

    With OIDC_AUDIENCE empty the `aud` check is skipped: any valid token from
    the issuer is accepted, whichever client it was issued to. That is for
    deployments where the issuer can't mint tokens for this API; they must
    narrow access some other way (e.g. through roles).

    Raises AuthError on any failure.
    """
    if not settings.OIDC_ISSUER_URL:
        raise AuthError("OIDC_ISSUER_URL not configured")

    try:
        jwks_client = await _get_jwks_client()
        return await asyncio.to_thread(_verify_sync, token, jwks_client)
    except jwt.PyJWTError as e:
        log.info("token verification failed: %s", e)
        raise AuthError(str(e)) from e
    except httpx.HTTPError as e:
        log.warning("JWKS/discovery fetch failed: %s", e)
        raise AuthError("could not reach identity provider") from e
