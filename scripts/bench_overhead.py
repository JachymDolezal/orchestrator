"""What the orchestrator adds to one tool call (thesis, Overhead section).

Run it where the orchestrator runs, with its settings (DATABASE_URL,
MCP_IDENTITY_PRIVATE_KEY), against a tool server that orchestrator can reach:

    uv run python scripts/bench_overhead.py --server http://localhost:8001 --tool list_invoices
    docker compose exec orchestrator sh -c 'MCP_IDENTITY_PRIVATE_KEY="$(cat /keys/identity.pem)" \
        /app/.venv/bin/python scripts/bench_overhead.py --server http://mcp-example:8001 --tool list_pending_invoices'
    docker exec -i <orchestrator-container> python - --server <url> --tool <name> < scripts/bench_overhead.py

It only reads: the policy store is queried, never written. Use a small read-only tool.
"""

import argparse
import asyncio
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

from config import get_settings  # noqa: E402
from core.mcp import identity  # noqa: E402
from core.mcp.client import mcp_client  # noqa: E402
from core.store import Store  # noqa: E402

WARMUP = 3


def ms(samples_ns: list[int]) -> tuple[float, float]:
    """Median and 90th percentile, in milliseconds."""
    values = [s / 1e6 for s in samples_ns]
    return statistics.median(values), statistics.quantiles(values, n=10)[8]


async def timed(fn, runs: int) -> list[int]:
    for _ in range(WARMUP):
        await fn()
    samples = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        await fn()
        samples.append(time.perf_counter_ns() - start)
    return samples


def timed_sync(fn, runs: int) -> list[int]:
    for _ in range(WARMUP):
        fn()
    samples = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        fn()
        samples.append(time.perf_counter_ns() - start)
    return samples


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=os.path.dirname(os.path.abspath(__file__)), check=True).stdout.strip()
    except Exception:
        return "unknown"


async def main(args) -> None:
    settings = get_settings()
    store = Store(settings.DATABASE_URL, settings)
    await store.init()
    roles = [args.role]
    tool_args = json.loads(args.args)

    # Lists the server once, so every row below runs with a warm cache.
    tools, _ = await mcp_client.list_tools([args.server])
    if args.tool not in {t["function"]["name"] for t in tools}:
        raise SystemExit(f"{args.server} offers no tool {args.tool!r}")

    rows: list[tuple[str, list[int]]] = []

    rows.append(("Role check (policy store query)", await timed(
        lambda: mcp_client.is_tool_allowed(args.server, args.tool, roles, store), args.runs)))

    rows.append(("Signing the identity (ES256)", timed_sync(
        lambda: identity.mint_identity_assertion(args.user, roles, args.server), args.sign_runs)))

    rows.append((f"Tool list for a turn (cached, {len(tools)} tools)", await timed(
        lambda: mcp_client.list_tools([args.server], roles=roles, store=store), args.runs)))

    rows.append(("Full call through the orchestrator", await timed(
        lambda: mcp_client.call_tool(args.tool, tool_args, [args.server], user_id=args.user,
                                     roles=roles, server=args.server), args.runs)))

    # The same call on a session opened once, with one identity: what the tool itself costs.
    headers = {identity.IDENTITY_HEADER: identity.mint_identity_assertion(args.user, roles, args.server)}
    async with streamablehttp_client(f"{args.server}/mcp", headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            rows.append(("Bare call on an open MCP session", await timed(
                lambda: session.call_tool(args.tool, tool_args), args.runs)))

    await store.close()

    print(f"# {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC, commit {commit()}, "
          f"Python {platform.python_version()}, {platform.machine()}")
    print(f"# server {args.server}, tool {args.tool}, {args.runs} runs per row "
          f"({args.sign_runs} for signing), {WARMUP} warm-up runs not counted")
    print(f"{'Per tool call':<45} {'Median':>10} {'90th perc.':>12}")
    for name, samples in rows:
        median, p90 = ms(samples)
        print(f"{name:<45} {median:>8.3f} ms {p90:>9.3f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", required=True, help="tool server URL, as an agent lists it")
    parser.add_argument("--tool", required=True, help="a small read-only tool on that server")
    parser.add_argument("--args", default="{}", help="the tool's arguments as JSON")
    parser.add_argument("--user", default="bench-user")
    parser.add_argument("--role", default="user")
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--sign-runs", type=int, default=2000)
    asyncio.run(main(parser.parse_args()))
