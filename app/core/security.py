# app/core/security.py
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def _create_token(user_id: int, token_type: str, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": token_type,
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_access_token(user_id: int) -> str:
    return _create_token(
        user_id, "access", timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )


def create_refresh_token(user_id: int) -> str:
    return _create_token(user_id, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


def create_tracking_token(trip_id: int, lifetime: timedelta) -> str:
    """Signed, login-free tracking link token for a single trip."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(trip_id),
        "type": "tracking",
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_tracking_token(token: str) -> int:
    """Return the trip id from a tracking-link token; raises jwt.InvalidTokenError."""
    return int(decode_token_payload(token, "tracking")["sub"])


def decode_token_payload(token: str, expected_type: str) -> dict:
    """Decode a JWT and return the full payload (sub, jti, exp...).
    Raises jwt.InvalidTokenError on any problem."""
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected {expected_type} token")
    return payload


def decode_token(token: str, expected_type: str) -> int:
    """Decode a JWT and return the user id. Raises jwt.InvalidTokenError on any problem."""
    return int(decode_token_payload(token, expected_type)["sub"])
