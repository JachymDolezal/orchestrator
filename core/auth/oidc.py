"""OIDC token verification — provider-agnostic, resource-server side.

The orchestrator never performs a login flow — that's the frontend's job as
the OAuth client. This module only proves one thing about an incoming bearer
token: was it signed by one of the accepted issuers, for this audience (when
OIDC_AUDIENCE is set), and is it still valid. Nothing here is provider-specific;
it only relies on standard OIDC discovery + JWKS, so swapping providers is a
config change, not a rewrite.

Accepted issuers: OIDC_ISSUER_URLS (comma-separated), else OIDC_ISSUER_URL.
Several issuers are for platforms that sign tokens with more than one, such as
Bailey (bailey-auth, and agent-auth on live-dev). Each has its own key set; a
token is checked only against the key set of the issuer it names, and only if
that issuer is accepted.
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

# One JWKS client per issuer, built on first use.
_jwks_clients: dict[str, PyJWKClient] = {}
_init_lock = asyncio.Lock()


class AuthError(Exception):
    """Any token verification failure. Callers should respond 401 and log
    the detail server-side — the reason should not be echoed to the client."""


def accepted_issuers() -> list[str]:
    """The issuers whose tokens are accepted, exactly as they appear in `iss`."""
    raw = settings.OIDC_ISSUER_URLS or settings.OIDC_ISSUER_URL
    return [i.strip() for i in raw.split(",") if i.strip()]


async def _discover_jwks_uri(issuer: str) -> str:
    discovery_url = f"{issuer.rstrip('/')}/.well-known/openid-configuration"
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(discovery_url)
        resp.raise_for_status()
        jwks_uri = resp.json().get("jwks_uri")
    if not jwks_uri:
        raise AuthError(f"OIDC discovery document at {discovery_url} has no jwks_uri")
    return jwks_uri


async def _get_jwks_client(issuer: str) -> PyJWKClient:
    """The JWKS client of one accepted issuer, built from its discovered
    jwks_uri once.

    PyJWKClient itself handles per-key caching and refetches automatically
    when it sees an unknown `kid` (e.g. after the issuer rotates its signing
    key) — no need to hand-roll that caching/refresh logic here.
    """
    client = _jwks_clients.get(issuer)
    if client is not None:
        return client
    async with _init_lock:
        if issuer not in _jwks_clients:  # re-check: another request may have won the race
            jwks_uri = await _discover_jwks_uri(issuer)
            _jwks_clients[issuer] = PyJWKClient(jwks_uri, cache_keys=True)
    return _jwks_clients[issuer]


def _claimed_issuer(token: str) -> str:
    """The issuer a token names, read WITHOUT verifying it. Used only to pick
    which accepted issuer's key set to verify against; the verification
    itself then pins `iss` to that same issuer."""
    try:
        iss = jwt.decode(token, options={"verify_signature": False}).get("iss")
    except jwt.PyJWTError as e:
        raise AuthError(f"malformed token: {e}") from e
    if not isinstance(iss, str) or iss not in accepted_issuers():
        raise AuthError(f"token issuer {iss!r} is not accepted")
    return iss


def _verify_sync(token: str, jwks_client: PyJWKClient, issuer: str) -> dict:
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
        issuer=issuer,
        # PyJWT rejects a token that carries `aud` when no audience is given,
        # so skipping the check has to be explicit.
        options={"verify_aud": audience is not None},
    )


async def verify_token(token: str) -> dict:
    """Verify a bearer access token and return its validated claims.

    Checks that the token names an accepted issuer, then its signature
    against that issuer's current JWKS, `exp`, `nbf`, `iss` (must equal that
    issuer exactly), and `aud` (must include OIDC_AUDIENCE) — confirming this
    token was actually issued for this API, not just by the same issuer for
    some other app.

    With OIDC_AUDIENCE empty the `aud` check is skipped: any valid token from
    the issuers is accepted, whichever client it was issued to. That is for
    deployments where the issuer can't mint tokens for this API; they must
    narrow access some other way (e.g. through roles).

    Raises AuthError on any failure.
    """
    if not accepted_issuers():
        raise AuthError("no OIDC issuer configured")

    try:
        issuer = _claimed_issuer(token)
        jwks_client = await _get_jwks_client(issuer)
        return await asyncio.to_thread(_verify_sync, token, jwks_client, issuer)
    except AuthError as e:
        log.info("token verification failed: %s", e)
        raise
    except jwt.PyJWTError as e:
        log.info("token verification failed: %s", e)
        raise AuthError(str(e)) from e
    except httpx.HTTPError as e:
        log.warning("JWKS/discovery fetch failed: %s", e)
        raise AuthError("could not reach identity provider") from e
