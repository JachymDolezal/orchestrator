"""
Session management endpoints.

TODO: implement when persistence (PostgreSQL) is added.

Planned routes:
    POST   /sessions                 — create a new session (choose an agent)
    GET    /sessions                 — list sessions for the current user
    GET    /sessions/{session_id}    — session details + UIMessage history
    DELETE /sessions/{session_id}    — delete a session
"""

from fastapi import APIRouter

router = APIRouter(prefix="/sessions", tags=["sessions"])
