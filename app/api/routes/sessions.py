"""Session management API routes."""
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from app.storage.postgres_store import pg_store
from app.auth.permissions import get_accessible_kb_ids
from app.api.deps import require_role

router = APIRouter()


class SessionCreate(BaseModel):
    title: str = "新对话"
    kb_id: str | None = None  # associate session with a knowledge base


class SessionUpdate(BaseModel):
    title: str


@router.post("/")
async def create_session(req: SessionCreate, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Create a new chat session."""
    session = await pg_store.create_session(req.title, tenant_id=UUID(user["tenant_id"]), kb_id=UUID(req.kb_id) if req.kb_id else None)
    return session


@router.get("/")
async def list_sessions(
    limit: int = 50, offset: int = 0,
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """List all chat sessions with message counts."""
    accessible = await get_accessible_kb_ids(user)
    sessions = await pg_store.list_sessions(limit, offset, tenant_id=UUID(user["tenant_id"]), kb_ids=accessible)
    return sessions


@router.get("/{session_id}")
async def get_session(session_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Get session details with all messages."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    # Verify tenant ownership
    if session.get("tenant_id") and str(session["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = await pg_store.get_messages_by_session(session_id)
    session["messages"] = messages
    return session


@router.put("/{session_id}")
async def update_session(session_id: UUID, req: SessionUpdate, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Update session title."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.get("tenant_id") and str(session["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(status_code=404, detail="Session not found")

    await pg_store.update_session_title(session_id, req.title)
    return {"status": "ok"}


@router.delete("/{session_id}")
async def delete_session(session_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Delete session and all its messages."""
    session = await pg_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.get("tenant_id") and str(session["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(status_code=404, detail="Session not found")

    await pg_store.delete_session(session_id)
    return {"status": "ok"}
