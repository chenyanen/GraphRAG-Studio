"""Session management API routes."""
from uuid import UUID
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.storage.postgres_store import pg_store

router = APIRouter()


class SessionCreate(BaseModel):
    title: str = "新对话"


class SessionUpdate(BaseModel):
    title: str


@router.post("/")
async def create_session(req: SessionCreate):
    """Create a new chat session."""
    session = await pg_store.create_session(req.title)
    return session


@router.get("/")
async def list_sessions(limit: int = 50, offset: int = 0):
    """List all chat sessions with message counts."""
    sessions = await pg_store.list_sessions(limit, offset)
    return sessions


@router.get("/{session_id}")
async def get_session(session_id: UUID):
    """Get session details with all messages."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = await pg_store.get_messages_by_session(session_id)
    session["messages"] = messages
    return session


@router.put("/{session_id}")
async def update_session(session_id: UUID, req: SessionUpdate):
    """Update session title."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await pg_store.update_session_title(session_id, req.title)
    return {"status": "ok"}


@router.delete("/{session_id}")
async def delete_session(session_id: UUID):
    """Delete session and all its messages."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await pg_store.delete_session(session_id)
    return {"status": "ok"}
