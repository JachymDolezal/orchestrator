"""Tool policy rules — what the administrator's policy store decides (R8, S4).

Spec under test:
  - effective risk is the stricter of the tool server's declared tier and the admin's;
    neither side can lower the other, and an unknown tier counts as high
  - only the policy store opens a tool to non-admins: a tool server declaring
    restricted:false opens nothing; "*" opens a tool to any signed-in user
  - admins may use every known tool; nobody may use a tool no listed server provides

Run from the repo root:
    uv run --with pytest python -m pytest tests -v
"""

import os

os.environ.setdefault("LLM_API_KEY", "test")

import asyncio

import pytest

from config import get_settings
from core.mcp.client import MCPClient, root_cause
from models.tool_policy import ToolPolicyRecord, effective_risk


def admin_set(risk):
    return ToolPolicyRecord(tool_name="t", risk=risk)


@pytest.mark.parametrize("declared,admin,expected", [
    ("low", None, "low"),
    ("low", admin_set(""), "low"),
    ("low", admin_set("high"), "high"),        # admin raises it
    ("high", admin_set("low"), "high"),        # admin cannot lower it
    ("medium", admin_set("low"), "medium"),
    (None, None, "high"),                      # no ::policy:: line
    ("bogus", admin_set(""), "high"),
    ("low", admin_set("bogus"), "low"),
])
def test_effective_risk_is_the_stricter_tier(declared, admin, expected):
    assert effective_risk(declared, admin) == expected


SERVER = "http://tools"
OTHER_SERVER = "http://other-tools"


class FakeToolPolicies:
    def __init__(self, policies):
        self.rows = policies

    async def get(self, server, name):
        return self.rows.get((server, name))


class PolicyStore:
    """Policies for tools on SERVER, keyed (server, name) like the real store."""

    def __init__(self, **policies):
        self.tool_policies = FakeToolPolicies(
            {(SERVER, name): ToolPolicyRecord(tool_name=name, server=SERVER, allowed_roles=roles)
             for name, roles in policies.items()})


@pytest.fixture
def client():
    c = MCPClient(get_settings())
    c._policy_cache = {
        SERVER: {
            "open_tool": {"risk": "low", "restricted": False},
            "hr_tool": {"risk": "low"},
            "public_tool": {"risk": "low"},
        },
        # Another connector offering a tool of the same name.
        OTHER_SERVER: {"hr_tool": {"risk": "low"}},
    }
    return c


def allowed(client, tool, roles, store, server=SERVER):
    return asyncio.run(client.is_tool_allowed(server, tool, roles, store))


def test_restricted_false_from_the_tool_server_opens_nothing(client):
    assert allowed(client, "open_tool", ["user"], PolicyStore()) is False


def test_policy_roles_open_the_tool_to_those_roles_only(client):
    store = PolicyStore(hr_tool=["hr"])
    assert allowed(client, "hr_tool", ["hr"], store) is True
    assert allowed(client, "hr_tool", ["user"], store) is False


def test_star_opens_the_tool_to_any_signed_in_user(client):
    assert allowed(client, "public_tool", ["user"], PolicyStore(public_tool=["*"])) is True
    assert allowed(client, "public_tool", [], PolicyStore(public_tool=["*"])) is True


def test_admin_may_use_every_tool(client):
    assert allowed(client, "hr_tool", ["admin"], PolicyStore()) is True


def test_unknown_tool_is_denied_even_with_a_policy(client):
    assert allowed(client, "ghost_tool", ["user"], PolicyStore(ghost_tool=["*"])) is False


def test_policy_line_restricted_key_is_not_needed_any_more(client):
    _, policy = client._parse_tool_description('Does a thing.\n\n::policy::{"risk":"high"}')
    assert policy == {"risk": "high"}


@pytest.mark.parametrize("description", [
    "Does a thing. ::policy::",
    "Does a thing.\n\n::policy::\n",
    "Does a thing.\n\n::policy::{not json",
    "Does a thing.\n\n::policy::[\"high\"]",
])
def test_a_missing_or_broken_policy_counts_as_high_risk(client, description):
    """One badly written tool must not take its server's other tools down with it."""
    text, policy = client._parse_tool_description(description)
    assert text == "Does a thing."
    assert policy == {"risk": "high"}


def test_root_cause_unwraps_nested_exception_groups():
    inner = ConnectionError("connection refused")
    wrapped = ExceptionGroup("unhandled errors in a TaskGroup", [ExceptionGroup("inner", [inner])])
    assert root_cause(wrapped) is inner
    assert root_cause(inner) is inner


def test_a_same_named_tool_on_another_server_does_not_inherit_the_policy(client):
    """A policy belongs to (server, tool): another connector's hr_tool stays closed."""
    store = PolicyStore(hr_tool=["hr"])
    assert allowed(client, "hr_tool", ["hr"], store) is True
    assert allowed(client, "hr_tool", ["hr"], store, server=OTHER_SERVER) is False
