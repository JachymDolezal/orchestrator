"""
Approval endpoints for multi-party escalation.

TODO: implement when OAuth and persistence are added.

Planned routes:
    GET    /approvals/pending            — list open approvals for the caller's role
    GET    /approvals/{approval_id}      — get a single approval request
    POST   /approvals/{approval_id}/respond  — approve / reject (any authorised user with matching role)

Design notes:
    - Callers authenticate with a scoped OAuth token (Keycloak JWT with role claims).
    - The orchestrator validates the token and checks the caller's role matches
      the approval_request.approver_role before accepting a response.
    - External integrations (Teams bot, Discord bot, email service) call these
      endpoints directly — the orchestrator does not own notification delivery.
    - When an approval is created, the orchestrator fires a webhook to a
      configured URL so external services can react without polling.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/approvals", tags=["approvals"])
