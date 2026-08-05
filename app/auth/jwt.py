"""JWT token encoding and decoding."""
from datetime import datetime, timedelta, timezone
from typing import Any
import jwt
from app.config import settings

ALGORITHM = "HS256"
DEFAULT_EXPIRE_HOURS = 24


def create_access_token(
    data: dict[str, Any],
    expires_hours: int = DEFAULT_EXPIRE_HOURS,
) -> str:
    """Create a JWT token with the given payload.

    Args:
        data: Claims to include in the token (e.g. tenant_id, user_id, role).
        expires_hours: Token lifetime in hours.

    Returns:
        Encoded JWT string.
    """
    payload = data.copy()
    now = datetime.now(timezone.utc)
    payload["iat"] = now
    payload["exp"] = now + timedelta(hours=expires_hours)
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT token.

    Args:
        token: The JWT string.

    Returns:
        Decoded payload dict.

    Raises:
        jwt.ExpiredSignatureError: If the token has expired.
        jwt.InvalidTokenError: If the token is invalid.
    """
    return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
