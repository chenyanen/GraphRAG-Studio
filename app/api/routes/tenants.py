"""Tenant and user management API routes (admin only)."""
import logging
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from app.storage.postgres_store import pg_store
from app.api.deps import require_role

logger = logging.getLogger(__name__)
router = APIRouter()


class TenantCreate(BaseModel):
    name: str
    display_name: str


class TenantUpdate(BaseModel):
    display_name: str | None = None
    status: str | None = None


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "viewer"


class UserUpdate(BaseModel):
    role: str | None = None
    status: str | None = None
    password: str | None = None


# ── Tenant management (super-admin: role=admin across all tenants) ──
# For simplicity, any admin can manage their own tenant.

@router.post("/")
async def create_tenant(
    req: TenantCreate,
    user: dict = Depends(require_role("admin")),
):
    """Create a new tenant. Only accessible by admin users."""
    # Check name uniqueness
    async with pg_store.pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT id FROM tenants WHERE name = $1", req.name
        )
    if existing:
        raise HTTPException(409, "Tenant name already exists")

    tenant = await pg_store.create_tenant(req.name, req.display_name)

    # Create default admin user for the new tenant
    await pg_store.create_user(
        tenant["id"], "admin", "admin123", role="admin"
    )

    return {
        "tenant": tenant,
        "default_admin": {"username": "admin", "password": "admin123"},
    }


@router.get("/")
async def list_tenants(user: dict = Depends(require_role("admin"))):
    """List all tenants."""
    return await pg_store.list_tenants()


@router.get("/{tenant_id}")
async def get_tenant(tenant_id: UUID, user: dict = Depends(require_role("admin"))):
    """Get tenant details."""
    tenant = await pg_store.get_tenant(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    return tenant


@router.patch("/{tenant_id}")
async def update_tenant(
    tenant_id: UUID, req: TenantUpdate,
    user: dict = Depends(require_role("admin")),
):
    """Update tenant info."""
    tenant = await pg_store.get_tenant(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    kwargs = {}
    if req.display_name is not None:
        kwargs["display_name"] = req.display_name
    if req.status is not None:
        if req.status not in ("active", "suspended"):
            raise HTTPException(400, "Status must be 'active' or 'suspended'")
        kwargs["status"] = req.status

    return await pg_store.update_tenant(tenant_id, **kwargs)


@router.post("/{tenant_id}/reset-key")
async def reset_api_key(tenant_id: UUID, user: dict = Depends(require_role("admin"))):
    """Reset tenant API key."""
    tenant = await pg_store.get_tenant(tenant_id)
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    new_key = await pg_store.reset_api_key(tenant_id)
    return {"api_key": new_key}


# ── User management ──

@router.get("/{tenant_id}/users")
async def list_users(tenant_id: UUID, user: dict = Depends(require_role("admin"))):
    """List users in a tenant."""
    # Admin can only manage users in their own tenant
    if str(user["tenant_id"]) != str(tenant_id):
        raise HTTPException(403, "Cannot manage users in another tenant")
    return await pg_store.list_users(tenant_id)


@router.post("/{tenant_id}/users")
async def create_user(
    tenant_id: UUID, req: UserCreate,
    user: dict = Depends(require_role("admin")),
):
    """Create a user in a tenant."""
    if str(user["tenant_id"]) != str(tenant_id):
        raise HTTPException(403, "Cannot manage users in another tenant")

    if req.role not in ("admin", "editor", "viewer"):
        raise HTTPException(400, "Role must be admin, editor, or viewer")

    # Check username uniqueness within tenant
    existing = await pg_store.get_user_by_username(tenant_id, req.username)
    if existing:
        raise HTTPException(409, "Username already exists in this tenant")

    if len(req.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")

    new_user = await pg_store.create_user(tenant_id, req.username, req.password, req.role)
    return new_user


@router.patch("/{tenant_id}/users/{user_id}")
async def update_user(
    tenant_id: UUID, user_id: UUID, req: UserUpdate,
    user: dict = Depends(require_role("admin")),
):
    """Update a user's role, status, or password."""
    if str(user["tenant_id"]) != str(tenant_id):
        raise HTTPException(403, "Cannot manage users in another tenant")

    target = await pg_store.get_user_by_id(user_id)
    if not target or str(target["tenant_id"]) != str(tenant_id):
        raise HTTPException(404, "User not found")

    kwargs = {}
    if req.role is not None:
        if req.role not in ("admin", "editor", "viewer"):
            raise HTTPException(400, "Role must be admin, editor, or viewer")
        kwargs["role"] = req.role
    if req.status is not None:
        if req.status not in ("active", "disabled"):
            raise HTTPException(400, "Status must be 'active' or 'disabled'")
        kwargs["status"] = req.status
    if req.password is not None:
        if len(req.password) < 6:
            raise HTTPException(400, "Password must be at least 6 characters")
        kwargs["password"] = req.password

    return await pg_store.update_user(user_id, **kwargs)


@router.delete("/{tenant_id}/users/{user_id}")
async def delete_user(
    tenant_id: UUID, user_id: UUID,
    user: dict = Depends(require_role("admin")),
):
    """Delete a user from a tenant."""
    if str(user["tenant_id"]) != str(tenant_id):
        raise HTTPException(403, "Cannot manage users in another tenant")

    target = await pg_store.get_user_by_id(user_id)
    if not target or str(target["tenant_id"]) != str(tenant_id):
        raise HTTPException(404, "User not found")

    # Prevent self-deletion
    if str(user["user_id"]) == str(user_id):
        raise HTTPException(400, "Cannot delete yourself")

    await pg_store.delete_user(user_id)
    return {"status": "deleted"}
