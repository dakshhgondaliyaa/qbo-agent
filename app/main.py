from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agent import handle_message
from app.database import get_connection, init_db

app = FastAPI(title="QuickBooks Bookkeeping Agent")

STATIC_DIR = Path(__file__).parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("startup")
def startup() -> None:
    init_db()


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    reply = await handle_message(req.message)
    return ChatResponse(reply=reply)


@app.get("/actions")
def list_actions() -> list[dict]:
    """Plain-code audit trail — every real write the agent made, independent
    of what it claimed in the chat reply. This is how you check request #1
    actually happened, and it's what the Loom should show being checked."""
    conn = get_connection()
    rows = conn.execute("SELECT * FROM actions ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]
