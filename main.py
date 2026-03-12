import uvicorn
from fastapi import FastAPI

from routes.chat import router as chat_router
from session import Session

app = FastAPI()
app.state.session = Session("default")

app.include_router(chat_router)


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
