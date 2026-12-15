"""The identity assertion sent to MCP servers (R3, T4, T7).

Spec under test:
  - signed with ES256 by the configured EC P-256 key, with a key id
  - names the server it is for (aud); minting one for no server is refused
  - the published key set holds only the public key, and verifies it
  - a missing key or a key of another type fails, never signs with nothing
"""

import os

os.environ.setdefault("LLM_API_KEY", "test")

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from config import get_settings
from core.mcp import identity


def _pem(key) -> str:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


@pytest.fixture
def key(monkeypatch):
    k = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(get_settings(), "MCP_IDENTITY_PRIVATE_KEY", _pem(k))
    return k


def test_assertion_is_es256_for_one_server(key):
    token = identity.mint_identity_assertion("alice", ["user"], "http://tools:8080")
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "ES256" and header["kid"]
    claims = jwt.decode(token, key.public_key(), algorithms=["ES256"], audience="http://tools:8080")
    assert claims["sub"] == "alice" and claims["roles"] == ["user"]
    with pytest.raises(jwt.InvalidAudienceError):
        jwt.decode(token, key.public_key(), algorithms=["ES256"], audience="http://other:8080")


def test_an_assertion_must_name_its_server(key):
    with pytest.raises(ValueError):
        identity.mint_identity_assertion("alice", [], "")


def test_the_published_key_set_is_public_and_verifies(key):
    token = identity.mint_identity_assertion("alice", [], "http://tools:8080")
    [jwk] = identity.public_jwks()["keys"]
    assert "d" not in jwk
    assert jwk["kid"] == jwt.get_unverified_header(token)["kid"]
    jwt.decode(token, jwt.PyJWK(jwk).key, algorithms=["ES256"], audience="http://tools:8080")


def test_a_pem_with_escaped_newlines_works(monkeypatch, key):
    monkeypatch.setattr(get_settings(), "MCP_IDENTITY_PRIVATE_KEY", _pem(key).replace("\n", "\\n"))
    token = identity.mint_identity_assertion("alice", [], "http://tools:8080")
    jwt.decode(token, key.public_key(), algorithms=["ES256"], audience="http://tools:8080")


def test_no_key_never_signs(monkeypatch):
    monkeypatch.setattr(get_settings(), "MCP_IDENTITY_PRIVATE_KEY", "")
    with pytest.raises(RuntimeError):
        identity.mint_identity_assertion("alice", [], "http://tools:8080")


def test_a_key_that_is_not_p256_is_refused(monkeypatch):
    monkeypatch.setattr(get_settings(), "MCP_IDENTITY_PRIVATE_KEY",
                        _pem(rsa.generate_private_key(public_exponent=65537, key_size=2048)))
    with pytest.raises(ValueError):
        identity.signing_key()
