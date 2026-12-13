"""Fixtures for the integration tests (see it_harness.py for what is real and what is fake).

Needs the disposable test Postgres:
    ./scripts/testdb_up.sh          # port 5433, tmpfs
Run (from outside the repo, so the real .env is not loaded):
    PYTHONPATH=<repo> uv run --project <repo> --with pytest python -m pytest <repo>/tests/integration -v -rA
The tests are skipped when the database is not reachable.
"""

import importlib
import os
import socket
import sys
from urllib.parse import urlparse

import pytest

# Settings are read at import time in several modules; give them a sane
# environment before anything from the orchestrator is imported.
os.environ.setdefault("LLM_API_KEY", "test")

from it_harness import (  # noqa: E402
    AUDIENCE, IDENTITY_PRIVATE_KEY_PEM, IDENTITY_PUBLIC_KEY, ISSUER, WEBHOOK_SECRET, Environment, FakeJWKS, IdentityProvider, WebhookReceiver,
)
from it_tool_server import ToolServer  # noqa: E402

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://orchestrator:orchestrator@localhost:5433/orchestrator_test",
)


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: needs the test Postgres (scripts/testdb_up.sh)")


def pytest_collection_modifyitems(config, items):
    here = os.path.dirname(__file__)
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(pytest.mark.integration)


def _db_reachable() -> bool:
    u = urlparse(DATABASE_URL.replace("+asyncpg", ""))
    try:
        with socket.create_connection((u.hostname, u.port or 5432), timeout=1):
            return True
    except OSError:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


SETTINGS = {
    "LLM_API_KEY": "test",
    "OIDC_ISSUER_URL": ISSUER,
    "OIDC_AUDIENCE": AUDIENCE,
    "AUTH_DISABLED": False,
    "AUTH_PROVIDER": "keycloak",
    "MCP_IDENTITY_PRIVATE_KEY": IDENTITY_PRIVATE_KEY_PEM,
    "MCP_SERVER_URL": "",
    "DATABASE_URL": DATABASE_URL,
    "WEBHOOK_SECRET": WEBHOOK_SECRET,
    "SERVICE_TOKENS": {},
    "FAILURE_BUDGET": 3,
    "MAX_ITERATIONS": 10,
    "APPROVAL_TIMEOUT_SECONDS": 3600,
    "CORS_ORIGINS": [],
}


@pytest.fixture(scope="session")
def _parts():
    if not _db_reachable():
        pytest.skip(f"test database not reachable ({DATABASE_URL}); run scripts/testdb_up.sh")
    tool_server = ToolServer(IDENTITY_PUBLIC_KEY)
    tool_server.start(_free_port())
    # A second connector offering tools of the same names (another business
    # process, or another stage of the same one).
    other_tool_server = ToolServer(IDENTITY_PUBLIC_KEY)
    other_tool_server.start(_free_port())
    webhook = WebhookReceiver()
    yield tool_server, other_tool_server, webhook, IdentityProvider()
    tool_server.stop()
    other_tool_server.stop()
    webhook.stop()


def patch_settings(monkeypatch, **values):
    """Set values on every Settings instance the orchestrator's modules hold."""
    from config import Settings
    from core.mcp.client import mcp_client
    instances = {id(mcp_client.settings): mcp_client.settings}
    for mod in list(sys.modules.values()):
        s = getattr(mod, "settings", None)
        if isinstance(s, Settings):
            instances[id(s)] = s
    for s in instances.values():
        for key, value in values.items():
            monkeypatch.setattr(s, key, value)


@pytest.fixture
def h(_parts, monkeypatch):
    """The integration environment. Use as `h.run(scenario)` with an async scenario(harness)."""
    tool_server, other_tool_server, webhook, idp = _parts
    for key, value in {**SETTINGS, "WEBHOOK_URL": webhook.url}.items():
        monkeypatch.setenv(key, value if isinstance(value, str) else __import__("json").dumps(value))
    # Modules the unit tests imported first (core.auth.oidc among them) hold
    # Settings built without these values: patch them before main's
    # import-time checks read them, and again after for what main imports.
    patch_settings(monkeypatch, **SETTINGS, WEBHOOK_URL=webhook.url)
    importlib.import_module("main")  # real app; import-time config checks run here
    patch_settings(monkeypatch, **SETTINGS, WEBHOOK_URL=webhook.url)

    from core.auth import oidc
    monkeypatch.setattr(oidc, "_jwks_clients", {ISSUER: FakeJWKS(idp.public_key)})

    env = Environment(DATABASE_URL, tool_server, webhook, idp, other_tool_server)
    env.patch_settings = lambda **values: patch_settings(monkeypatch, **values)
    return env
