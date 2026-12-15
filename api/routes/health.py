from fastapi import APIRouter

router = APIRouter(prefix="/healthz", tags=["health"])

@router.get("", include_in_schema=False)
async def healthz():
    return {"status": "ok"}
