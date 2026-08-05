"""FastAPI dependency injection for authentication and authorization."""
from fastapi import Request, HTTPException


def get_current_user(request: Request) -> dict:
    """Extract the authenticated user from request state.

    Returns:
        Dict with keys: tenant_id, user_id, username, role

    Raises:
        HTTPException 401: If no user is set (middleware skipped).
    """
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


def require_role(*roles: str):
    """Dependency factory: require the current user to have one of the given roles.

    Usage:
        @router.post("/upload")
        async def upload(user: dict = Depends(require_role("admin", "editor"))):
            ...
    """
    def checker(request: Request) -> dict:
        user = get_current_user(request)
        if user["role"] not in roles:
            raise HTTPException(403, "Insufficient permissions")
        return user
    return checker
