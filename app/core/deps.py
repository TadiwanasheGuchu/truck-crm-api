# app/core/deps.py
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models.user import User, UserRole
from app.services.audit import current_company_id, current_user_id

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

CREDENTIALS_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_any_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """Authenticated user of any role — auth endpoints only."""
    try:
        user_id = decode_token(token, expected_type="access")
    except jwt.InvalidTokenError:
        raise CREDENTIALS_EXC from None

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise CREDENTIALS_EXC
    # actor for the automatic audit trail (app/services/audit.py)
    current_user_id.set(user.id)
    current_company_id.set(user.company_id)
    return user


def get_current_user(user: User = Depends(get_any_user)) -> User:
    """Internal-API user: portal (client_user) accounts are shut out entirely —
    they only ever see /portal."""
    if user.role == UserRole.client_user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Portal accounts cannot access this API",
        )
    return user


def get_portal_user(user: User = Depends(get_any_user)) -> User:
    """A client_user attached to a Client record — the /portal audience."""
    if user.role != UserRole.client_user or user.client_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Portal access requires a client account",
        )
    return user


def require_roles(*roles: str):
    def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.value not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions",
            )
        return current_user

    return checker
