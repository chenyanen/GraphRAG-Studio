"""Knowledge base models."""
from uuid import UUID
from pydantic import BaseModel


class KnowledgeBaseCreate(BaseModel):
    name: str
    description: str = ""
    visibility: str = "private"  # shared | private


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    visibility: str | None = None


class KnowledgeBaseResponse(BaseModel):
    id: str
    tenant_id: str
    owner_id: str
    owner_name: str = ""
    name: str
    description: str
    visibility: str
    member_count: int = 0
    doc_count: int = 0
    created_at: str
    updated_at: str
    user_role: str | None = None  # current user's effective role


class KbMemberCreate(BaseModel):
    user_id: str
    role: str  # editor | viewer


class KbMemberUpdate(BaseModel):
    role: str  # editor | viewer


class KbMemberResponse(BaseModel):
    user_id: str
    username: str
    role: str
    granted_by: str
    granted_by_name: str = ""
    created_at: str


class TransferOwnerRequest(BaseModel):
    new_owner_id: str
