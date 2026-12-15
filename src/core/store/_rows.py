"""Decoding JSONB columns. asyncpg usually returns them as Python objects
already, but a value written as a JSON string comes back as a string."""

import json


def json_list(value) -> list:
    return value if isinstance(value, list) else json.loads(value or "[]")


def json_dict(value) -> dict:
    return value if isinstance(value, dict) else json.loads(value or "{}")
