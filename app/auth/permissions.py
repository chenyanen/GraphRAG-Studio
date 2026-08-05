"""Knowledge base permission checking utilities."""
import logging
from uuid import UUID
from fastapi import HTTPException, Request
from app.storage.postgres_store import pg_store

logger = logging.getLogger(__name__)

# Role hierarchy for permission checks
ROLE_HIERARCHY = {"owner": 4, "admin": 3, "editor": 2, "viewer": 1, None: 0}


async def get_user_kb_role(user: dict, kb: dict) -> str | None:
    """Get the effective role of a user on a knowledge base.

    Returns: "owner" | "admin" | "editor" | "viewer" | None
    """
    tenant_role = user.get("role", "viewer")
    user_id = user["user_id"]
    tenant_id = user["tenant_id"]

    # 1. Tenant admin has admin-level access to all KBs in their tenant
    if tenant_role == "admin" and str(kb["tenant_id"]) == tenant_id:
        return "admin"

    # 2. Check if user is the KB owner
    if str(kb["owner_id"]) == user_id:
        return "owner"

    # 3. Shared KBs: all tenant users have at least viewer access
    if kb["visibility"] == "shared" and str(kb["tenant_id"]) == tenant_id:
        if tenant_role in ("admin", "editor"):
            return "editor"
        return "viewer"

    # 4. Private KB: check kb_members
    member = await pg_store.get_kb_member(kb["id"], UUID(user_id))
    if member:
        return member["role"]

    return None


def check_kb_permission(user_role: str | None, required: str) -> bool:
    """Check if user_role meets the required permission level."""
    return ROLE_HIERARCHY.get(user_role, 0) >= ROLE_HIERARCHY.get(required, 0)


async def get_accessible_kb_ids(user: dict) -> list[UUID]:
    """Get all knowledge base IDs the user can access."""
    user_id = UUID(user["user_id"])
    tenant_id = UUID(user["tenant_id"])
    tenant_role = user.get("role", "viewer")

    return await pg_store.get_accessible_kb_ids(user_id, tenant_id, tenant_role)


async def require_kb_access(kb_id: UUID, user: dict, required_role: str = "viewer") -> dict:
    """Validate user has required access to a knowledge base. Returns KB record."""
    kb = await pg_store.get_kb(kb_id)
    if not kb:
        raise HTTPException(404, "Knowledge base not found")

    # Tenant isolation check
    if str(kb["tenant_id"]) != user["tenant_id"]:
        raise HTTPException(404, "Knowledge base not found")

    role = await get_user_kb_role(user, kb)
    if not check_kb_permission(role, required_role):
        raise HTTPException(403, f"Insufficient permissions (need {required_role}, have {role})")

    return kb
