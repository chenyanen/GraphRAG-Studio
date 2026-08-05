"""Knowledge base management API routes."""
import logging
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from app.api.deps import get_current_user
from app.storage.postgres_store import pg_store
from app.auth.permissions import (
    get_user_kb_role,
    check_kb_permission,
    get_accessible_kb_ids,
    require_kb_access,
)
from app.models.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseUpdate,
    KbMemberCreate,
    KbMemberUpdate,
    TransferOwnerRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Knowledge Base CRUD ──


@router.post("/")
async def create_kb(body: KnowledgeBaseCreate, user: dict = Depends(get_current_user)):
    """Create a new knowledge base. Any authenticated user can create."""
    kb = await pg_store.create_kb(
        tenant_id=UUID(user["tenant_id"]),
        owner_id=UUID(user["user_id"]),
        name=body.name,
        description=body.description,
        visibility=body.visibility,
    )
    return _format_kb(kb, user_role="owner")


@router.get("/")
async def list_kbs(user: dict = Depends(get_current_user)):
    """List knowledge bases accessible to the current user."""
    user_id = UUID(user["user_id"])
    tenant_id = UUID(user["tenant_id"])
    tenant_role = user.get("role", "viewer")

    if tenant_role == "admin":
        kbs = await pg_store.list_kbs(tenant_id)
    else:
        accessible_ids = await get_accessible_kb_ids(user)
        if not accessible_ids:
            return []
        # Fetch full KB records for accessible IDs
        kbs = []
        all_kbs = await pg_store.list_kbs(tenant_id)
        kb_id_set = set(str(i) for i in accessible_ids)
        for kb in all_kbs:
            if str(kb["id"]) in kb_id_set:
                kbs.append(kb)

    result = []
    for kb in kbs:
        role = await get_user_kb_role(user, kb)
        result.append(_format_kb(kb, user_role=role))
    return result


@router.get("/{kb_id}")
async def get_kb(kb_id: UUID, user: dict = Depends(get_current_user)):
    """Get knowledge base details."""
    kb = await require_kb_access(kb_id, user, "viewer")
    role = await get_user_kb_role(user, kb)
    return _format_kb(kb, user_role=role)


@router.patch("/{kb_id}")
async def update_kb(kb_id: UUID, body: KnowledgeBaseUpdate, user: dict = Depends(get_current_user)):
    """Update knowledge base info. Requires editor or above."""
    kb = await require_kb_access(kb_id, user, "editor")
    await pg_store.update_kb(
        kb_id,
        name=body.name,
        description=body.description,
        visibility=body.visibility,
    )
    return {"status": "ok"}


@router.delete("/{kb_id}")
async def delete_kb(kb_id: UUID, user: dict = Depends(get_current_user)):
    """Delete a knowledge base. Only owner or admin can delete."""
    kb = await require_kb_access(kb_id, user, "owner")
    # Admin can also delete (require_kb_access returns "admin" for tenant admins)
    await pg_store.delete_kb(kb_id)
    return {"status": "deleted", "kb_id": str(kb_id)}


# ── Ownership Transfer ──


@router.post("/{kb_id}/transfer")
async def transfer_ownership(kb_id: UUID, body: TransferOwnerRequest, user: dict = Depends(get_current_user)):
    """Transfer KB ownership to another user. Only current owner can transfer."""
    kb = await require_kb_access(kb_id, user, "owner")

    new_owner_id = UUID(body.new_owner_id)
    # Verify new owner exists in the same tenant
    new_owner = await pg_store.get_user_by_id(new_owner_id)
    if not new_owner or str(new_owner["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(404, "Target user not found in this tenant")

    if str(new_owner_id) == user["user_id"]:
        raise HTTPException(400, "You are already the owner")

    # Transfer ownership
    await pg_store.transfer_kb_ownership(kb_id, new_owner_id)

    # Old owner becomes editor member (so they don't lose access)
    await pg_store.add_kb_member(kb_id, UUID(user["user_id"]), "editor", new_owner_id)

    # If new owner was a member, remove their membership (owner doesn't need it)
    await pg_store.remove_kb_member(kb_id, new_owner_id)

    return {"status": "ok", "new_owner_id": body.new_owner_id}


# ── Member Management ──


@router.get("/{kb_id}/members")
async def list_members(kb_id: UUID, user: dict = Depends(get_current_user)):
    """List KB members. Requires at least viewer access."""
    await require_kb_access(kb_id, user, "viewer")
    members = await pg_store.list_kb_members(kb_id)
    return members


@router.post("/{kb_id}/members")
async def add_member(kb_id: UUID, body: KbMemberCreate, user: dict = Depends(get_current_user)):
    """Add a member to the KB. Requires editor or above."""
    kb = await require_kb_access(kb_id, user, "editor")

    target_user_id = UUID(body.user_id)
    target_user = await pg_store.get_user_by_id(target_user_id)
    if not target_user or str(target_user["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(404, "User not found in this tenant")

    # Cannot add the owner as a member
    if str(kb["owner_id"]) == body.user_id:
        raise HTTPException(400, "KB owner doesn't need to be added as a member")

    # Cannot give admin-level roles via membership
    if body.role not in ("editor", "viewer"):
        raise HTTPException(400, "Role must be 'editor' or 'viewer'")

    await pg_store.add_kb_member(kb_id, target_user_id, body.role, UUID(user["user_id"]))
    return {"status": "ok"}


@router.patch("/{kb_id}/members/{member_user_id}")
async def update_member(kb_id: UUID, member_user_id: UUID, body: KbMemberUpdate, user: dict = Depends(get_current_user)):
    """Update a member's role. Requires editor or above."""
    await require_kb_access(kb_id, user, "editor")

    if body.role not in ("editor", "viewer"):
        raise HTTPException(400, "Role must be 'editor' or 'viewer'")

    existing = await pg_store.get_kb_member(kb_id, member_user_id)
    if not existing:
        raise HTTPException(404, "Member not found")

    await pg_store.update_kb_member(kb_id, member_user_id, body.role)
    return {"status": "ok"}


@router.delete("/{kb_id}/members/{member_user_id}")
async def remove_member(kb_id: UUID, member_user_id: UUID, user: dict = Depends(get_current_user)):
    """Remove a member from the KB. Requires editor or above."""
    await require_kb_access(kb_id, user, "editor")

    existing = await pg_store.get_kb_member(kb_id, member_user_id)
    if not existing:
        raise HTTPException(404, "Member not found")

    await pg_store.remove_kb_member(kb_id, member_user_id)
    return {"status": "ok"}


# ── Helpers ──


def _format_kb(kb: dict, user_role: str | None = None) -> dict:
    """Format a KB record for API response."""
    return {
        "id": str(kb["id"]),
        "tenant_id": str(kb["tenant_id"]),
        "owner_id": str(kb["owner_id"]),
        "owner_name": kb.get("owner_name", ""),
        "name": kb["name"],
        "description": kb.get("description", ""),
        "visibility": kb["visibility"],
        "member_count": kb.get("member_count", 0),
        "doc_count": kb.get("doc_count", 0),
        "created_at": str(kb["created_at"]),
        "updated_at": str(kb["updated_at"]),
        "user_role": user_role,
    }
