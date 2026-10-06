"""
Package serving — distributes the @bitswan/orchestrator-ui npm tarball so
frontend apps can install it via URL without a private registry:

    "@bitswan/orchestrator-ui": "http://orchestrator/packages/orchestrator-ui-latest.tgz"

Auth is intentionally NOT required here: npm install runs at build time outside a
browser session, so adding a Bearer token would complicate the install command.
Restrict access at the network/ingress level if needed.
"""

import pathlib
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(prefix="/packages", tags=["packages"])

_PACKAGES_DIR = pathlib.Path(__file__).parent.parent.parent / "packages"

_KNOWN = {
    "orchestrator-ui-latest.tgz": {
        "path": _PACKAGES_DIR / "orchestrator-ui-latest.tgz",
        "media_type": "application/gzip",
        "filename": "bitswan-orchestrator-ui-latest.tgz",
    },
}


@router.get("")
async def list_packages():
    """List available npm packages served by this orchestrator."""
    return {
        "packages": [
            {
                "name": "@bitswan/orchestrator-ui",
                "url": "/packages/orchestrator-ui-latest.tgz",
                "install": '"@bitswan/orchestrator-ui": "http://<orchestrator-host>/packages/orchestrator-ui-latest.tgz"',
                "description": "React hooks and components for integrating with the Bitswan Orchestrator (useOrchestratorChat, ApprovalCard, ToolCallBadge, MarkdownMessage).",
            }
        ]
    }


@router.get("/{filename}")
async def get_package(filename: str):
    """Download an npm package tarball."""
    entry = _KNOWN.get(filename)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Package '{filename}' not found.")
    if not entry["path"].exists():
        raise HTTPException(status_code=503, detail="Package not built yet. Run 'npm run build && npm pack' in packages/orchestrator-ui/.")
    return FileResponse(
        path=str(entry["path"]),
        media_type=entry["media_type"],
        filename=entry["filename"],
    )
