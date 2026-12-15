"""Where the orchestrator fetches an issuer's discovery document (core/auth/oidc.py)."""

import asyncio

import pytest

from config import get_settings
from core.auth import oidc

PUBLIC = "http://localhost:8080/realms/orchestrator"
INTERNAL = "http://keycloak:8080/realms/orchestrator"


class FakeClient:
    fetched: list[str] = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        FakeClient.fetched.append(url)

        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"jwks_uri": "http://keycloak:8080/certs"}
        return Resp()


@pytest.fixture(autouse=True)
def fake_http(monkeypatch):
    FakeClient.fetched = []
    monkeypatch.setattr(oidc.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(get_settings(), "OIDC_ISSUER_URL", PUBLIC)


def discover(issuer):
    return asyncio.run(oidc._discover_jwks_uri(issuer))


def test_without_a_discovery_url_the_issuer_itself_is_asked(monkeypatch):
    monkeypatch.setattr(get_settings(), "OIDC_DISCOVERY_URL", "")
    discover(PUBLIC)
    assert FakeClient.fetched == [f"{PUBLIC}/.well-known/openid-configuration"]


def test_the_discovery_url_replaces_the_issuers_public_address(monkeypatch):
    monkeypatch.setattr(get_settings(), "OIDC_DISCOVERY_URL", INTERNAL)
    assert discover(PUBLIC) == "http://keycloak:8080/certs"
    assert FakeClient.fetched == [f"{INTERNAL}/.well-known/openid-configuration"]


def test_the_discovery_url_applies_only_to_its_own_issuer(monkeypatch):
    monkeypatch.setattr(get_settings(), "OIDC_DISCOVERY_URL", INTERNAL)
    discover("https://other-idp.example/realm")
    assert FakeClient.fetched == ["https://other-idp.example/realm/.well-known/openid-configuration"]
