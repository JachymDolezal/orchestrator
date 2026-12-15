"""Token verification with several issuers, and roles from the groups claim.

Spec under test:
  - a token is accepted only from an issuer in OIDC_ISSUER_URLS (else OIDC_ISSUER_URL),
    and is verified against the key set of the issuer it names
  - a token naming one accepted issuer but signed with another's key is rejected
  - an unaccepted issuer is rejected before any key set is fetched
  - a token for another audience, or without one, is rejected; OIDC_AUDIENCE is required
  - AUTH_PROVIDER=groups: roles are the `groups` entries; only ADMIN_GROUP
    grants admin, and a group named like an orchestrator role grants nothing

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from config import get_settings
from core.auth import oidc, roles

PRIMARY = "https://auth.example.test"
SECOND = "https://second-auth.example.test"
OTHER = "https://evil.example.test"


class Issuer:
    def __init__(self, url):
        self.url = url
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def token(self, *, iss=None, aud="bitswan-apps", groups=("finance",), key=None):
        now = int(time.time())
        claims = {"iss": iss or self.url, "sub": "alice@example.test",
                  "iat": now, "exp": now + 600, "groups": list(groups)}
        if aud is not None:
            claims["aud"] = aud
        return jwt.encode(claims, key or self.private_key, algorithm="RS256")


class FakeJWKS:
    def __init__(self, issuer):
        self._key = type("SigningKey", (), {"key": issuer.private_key.public_key()})()

    def get_signing_key_from_jwt(self, token):
        return self._key


@pytest.fixture
def issuers(monkeypatch):
    primary, second = Issuer(PRIMARY), Issuer(SECOND)
    monkeypatch.setattr(get_settings(), "OIDC_ISSUER_URLS", f"{PRIMARY}, {SECOND}")
    monkeypatch.setattr(get_settings(), "OIDC_ISSUER_URL", "")
    monkeypatch.setattr(get_settings(), "OIDC_AUDIENCE", "bitswan-apps")
    monkeypatch.setattr(oidc, "_jwks_clients", {PRIMARY: FakeJWKS(primary), SECOND: FakeJWKS(second)})
    return primary, second


def verify(token):
    return asyncio.run(oidc.verify_token(token))


def test_each_accepted_issuer_verifies_its_own_tokens(issuers):
    primary, second = issuers
    assert verify(primary.token())["iss"] == PRIMARY
    assert verify(second.token())["iss"] == SECOND


def test_token_naming_one_issuer_signed_by_another_is_rejected(issuers):
    primary, second = issuers
    with pytest.raises(oidc.AuthError):
        verify(second.token(iss=PRIMARY))


def test_unaccepted_issuer_is_rejected_before_any_key_fetch(issuers, monkeypatch):
    async def no_fetch(issuer):
        raise AssertionError(f"fetched the key set of {issuer}")
    monkeypatch.setattr(oidc, "_get_jwks_client", no_fetch)
    with pytest.raises(oidc.AuthError):
        verify(Issuer(OTHER).token())


def test_token_for_another_audience_is_rejected(issuers):
    primary, _ = issuers
    with pytest.raises(oidc.AuthError):
        verify(primary.token(aud="some-other-app"))


def test_single_issuer_setting_still_works(monkeypatch):
    primary = Issuer(PRIMARY)
    monkeypatch.setattr(get_settings(), "OIDC_ISSUER_URLS", "")
    monkeypatch.setattr(get_settings(), "OIDC_ISSUER_URL", PRIMARY)
    monkeypatch.setattr(get_settings(), "OIDC_AUDIENCE", "bitswan-apps")
    monkeypatch.setattr(oidc, "_jwks_clients", {PRIMARY: FakeJWKS(primary)})
    assert oidc.accepted_issuers() == [PRIMARY]
    assert verify(primary.token())["sub"] == "alice@example.test"


def test_a_token_without_audience_is_rejected(issuers):
    primary, _ = issuers
    with pytest.raises(oidc.AuthError):
        verify(primary.token(aud=None))


def test_without_a_configured_audience_every_token_is_rejected(issuers, monkeypatch):
    primary, _ = issuers
    monkeypatch.setattr(get_settings(), "OIDC_AUDIENCE", "")
    with pytest.raises(oidc.AuthError):
        verify(primary.token())


# ── AUTH_PROVIDER=groups ─────────────────────────────────────────────────────

def group_roles(claims, monkeypatch, admin_group=""):
    monkeypatch.setattr(get_settings(), "ADMIN_GROUP", admin_group)
    return asyncio.run(roles.GroupsClaimRoleMapper().get_roles(claims, "token"))


def test_groups_are_roles(monkeypatch):
    assert group_roles({"groups": ["finance", "finance-approvers"]}, monkeypatch) == [
        "finance", "finance-approvers"]


def test_admin_comes_only_from_the_admin_group(monkeypatch):
    assert "admin" in group_roles({"groups": ["ops"]}, monkeypatch, admin_group="ops")
    assert "admin" not in group_roles({"groups": ["finance"]}, monkeypatch, admin_group="ops")
    assert "admin" not in group_roles({"groups": ["ops"]}, monkeypatch, admin_group="")


def test_group_named_like_an_orchestrator_role_grants_nothing(monkeypatch):
    got = group_roles({"groups": ["admin", "agent-author", "connector-admin", "finance"]}, monkeypatch,
                      admin_group="ops")
    assert got == ["finance"]


@pytest.mark.parametrize("claims", [{}, {"groups": "finance"}, {"groups": [1, None, ""]}])
def test_missing_or_malformed_groups_give_no_roles(claims, monkeypatch):
    assert group_roles(claims, monkeypatch, admin_group="ops") == []
