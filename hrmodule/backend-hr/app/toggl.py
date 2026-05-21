"""Toggl Track API v9 client.

Authentication: HTTP Basic Auth with API token as username, "api_token" as password.
Main API:    https://api.track.toggl.com/api/v9
Reports API: https://api.track.toggl.com/reports/api/v3

Workspace is hardcoded to "Time Management" (id 9017438).
Responses are cached in memory (10 min for metadata, 5 min for time entries).
Tracks X-Toggl-Quota-Remaining / X-Toggl-Quota-Resets-In from response headers.
"""

import os
import logging
import time
from datetime import date

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://api.track.toggl.com/api/v9"
REPORTS_URL = "https://api.track.toggl.com/reports/api/v3"

WORKSPACE_ID = 9017438
WORKSPACE_NAME = "Time Management"

# Simple TTL cache: key → (data, expiry_timestamp)
_cache: dict[str, tuple[object, float]] = {}
CACHE_TTL_META = 600  # 10 min for members, projects, tags
CACHE_TTL_ENTRIES = 300  # 5 min for time entries

# Last known quota info from Toggl response headers
quota_remaining: int | None = None
quota_resets_in: int | None = None


def _cache_get(key: str):
    entry = _cache.get(key)
    if entry and entry[1] > time.monotonic():
        return entry[0]
    return None


def _cache_set(key: str, data: object, ttl: int):
    _cache[key] = (data, time.monotonic() + ttl)


def _update_quota(resp: httpx.Response):
    global quota_remaining, quota_resets_in
    val = resp.headers.get("X-Toggl-Quota-Remaining")
    if val is not None:
        try:
            quota_remaining = int(val)
        except ValueError:
            pass
    val = resp.headers.get("X-Toggl-Quota-Resets-In")
    if val is not None:
        try:
            quota_resets_in = int(val)
        except ValueError:
            pass


def _get_api_token() -> str:
    token = os.environ.get("API_token", "")
    if not token:
        raise RuntimeError("Toggl API_token not configured in secrets")
    return token


def _auth() -> httpx.BasicAuth:
    return httpx.BasicAuth(username=_get_api_token(), password="api_token")


async def get_workspace_members() -> list[dict]:
    """GET /workspaces/{id}/workspace_users — cached."""
    key = "members"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    async with httpx.AsyncClient(base_url=BASE_URL, auth=_auth()) as client:
        resp = await client.get(f"/workspaces/{WORKSPACE_ID}/workspace_users")
        _update_quota(resp)
        resp.raise_for_status()
        data = resp.json()

    _cache_set(key, data, CACHE_TTL_META)
    return data


async def get_time_entries(start_date: date, end_date: date) -> list[dict]:
    """POST /reports/api/v3/workspace/{id}/search/time_entries — cached per date range."""
    key = f"entries:{start_date}:{end_date}"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    payload: dict = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }

    all_rows: list[dict] = []
    first_row_number = 1

    async with httpx.AsyncClient(base_url=REPORTS_URL, auth=_auth(), timeout=60.0) as client:
        while True:
            payload["first_row_number"] = first_row_number
            resp = await client.post(
                f"/workspace/{WORKSPACE_ID}/search/time_entries",
                json=payload,
            )
            _update_quota(resp)
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                break
            all_rows.extend(rows)
            logger.info("Toggl fetch: %d rows so far (page at %d)", len(all_rows), first_row_number)
            if len(rows) < 50:
                break
            first_row_number += len(rows)

    _cache_set(key, all_rows, CACHE_TTL_ENTRIES)
    return all_rows


async def get_workspace_tags() -> list[dict]:
    """GET /workspaces/{id}/tags — cached."""
    key = "tags"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    async with httpx.AsyncClient(base_url=BASE_URL, auth=_auth()) as client:
        resp = await client.get(f"/workspaces/{WORKSPACE_ID}/tags")
        _update_quota(resp)
        resp.raise_for_status()
        data = resp.json()

    _cache_set(key, data, CACHE_TTL_META)
    return data


async def get_workspace_projects() -> list[dict]:
    """GET /workspaces/{id}/projects — cached."""
    key = "projects"
    cached = _cache_get(key)
    if cached is not None:
        return cached

    async with httpx.AsyncClient(base_url=BASE_URL, auth=_auth()) as client:
        resp = await client.get(
            f"/workspaces/{WORKSPACE_ID}/projects",
            params={"active": "both"},
        )
        _update_quota(resp)
        resp.raise_for_status()
        data = resp.json()

    _cache_set(key, data, CACHE_TTL_META)
    return data
