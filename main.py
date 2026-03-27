import uvicorn
from fastapi import FastAPI

from api.routes.approvals import router as approvals_router
from api.routes.chat import router as chat_router
from api.routes.sessions import router as sessions_router
from config import Settings
from core.session import Session

settings = Settings()

app = FastAPI(title="Orchestrator")

# MVP: single in-memory session.
# Replace with a session store (PostgreSQL-backed) when persistence is added.
app.state.session = Session("default")

app.include_router(chat_router)
app.include_router(sessions_router)
app.include_router(approvals_router)


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.HOST_URL,
        port=settings.PORT,
        reload=True,
        log_level="info",
    )
