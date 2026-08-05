"""Authentication API routes: login, change password, current user info."""
import logging
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from app.auth.jwt import create_access_token
from app.auth.password import verify_password
from app.storage.postgres_store import pg_store
from app.api.deps import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()


class LoginRequest(BaseModel):
    tenant_name: str
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/login")
async def login(req: LoginRequest):
    """Authenticate user and return JWT token."""
    # Find tenant by name
    async with pg_store.pool.acquire() as conn:
        tenant = await conn.fetchrow(
            "SELECT * FROM tenants WHERE name = $1 AND status = 'active'",
            req.tenant_name,
        )
    if not tenant:
        raise HTTPException(401, "Invalid tenant or credentials")

    tenant_id = tenant["id"]

    # Find user
    user = await pg_store.get_user_by_username(tenant_id, req.username)
    if not user or user["status"] != "active":
        raise HTTPException(401, "Invalid tenant or credentials")

    # Verify password
    if not verify_password(req.password, user["password_hash"]):
        raise HTTPException(401, "Invalid tenant or credentials")

    # Create JWT
    token = create_access_token({
        "tenant_id": str(tenant_id),
        "tenant_name": tenant["name"],
        "user_id": str(user["id"]),
        "username": user["username"],
        "role": user["role"],
    })

    return {
        "token": token,
        "user": {
            "id": str(user["id"]),
            "username": user["username"],
            "role": user["role"],
            "tenant_id": str(tenant_id),
            "tenant_name": tenant["name"],
        },
    }


@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    """Get current authenticated user info."""
    return user


@router.post("/change-password")
async def change_password(
    req: ChangePasswordRequest,
    user: dict = Depends(get_current_user),
):
    """Change current user's password."""
    db_user = await pg_store.get_user_by_id(user["user_id"])
    if not db_user:
        raise HTTPException(404, "User not found")

    if not verify_password(req.old_password, db_user["password_hash"]):
        raise HTTPException(400, "Incorrect old password")

    if len(req.new_password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")

    await pg_store.update_user(user["user_id"], password=req.new_password)
    return {"status": "ok"}
