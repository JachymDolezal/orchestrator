"""Internal (authenticated) API routes.

All endpoints in this package are automatically protected by Keycloak JWT
validation. The validated claims are available via ``request.state.claims``.
In live-dev stage, authentication is skipped to allow Selenium testing.
"""

import os

from fastapi import APIRouter, Depends
from starlette.requests import Request

_stage = os.environ.get("BITSWAN_AUTOMATION_STAGE", "")

if _stage == "live-dev":
    async def _live_dev_auth(request: Request):
        """Stub auth for live-dev: set fake claims so routes that read them still work."""
        request.state.claims = {
            "preferred_username": "live-dev-user",
            "group_membership": [],
        }

    router = APIRouter(dependencies=[Depends(_live_dev_auth)])
else:
    from app.auth import require_auth

    router = APIRouter(dependencies=[Depends(require_auth)])

# Import sub-modules so their routes are registered on the router.
from app.routers.internal import root, count, gallery, hr, hr_import, db_management, toggl, onboarding, contract_templates, companies, workflows, ai_chat  # noqa: E402, F401
