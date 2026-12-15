from fastapi import APIRouter

from core.mcp.identity import public_jwks

router = APIRouter(prefix="/identity", tags=["identity"])


@router.get("/jwks.json")
async def identity_jwks():
    """The public key MCP servers verify the X-Orchestrator-Identity header
    with. Public by nature: it verifies identities, it cannot mint them."""
    return public_jwks()
