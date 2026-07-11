# app/routers/user.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.security import hash_password
from app.models.client import Client
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("/", response_model=UserResponse, status_code=201)
def create_user(
    payload: UserCreate,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=409, detail="Username already taken")

    if payload.role == UserRole.client_user:
        if payload.client_id is None:
            raise HTTPException(
                status_code=422, detail="client_user accounts require client_id"
            )
        client = (
            db.query(Client)
            .filter(
                Client.id == payload.client_id,
                Client.company_id == current_user.company_id,
                Client.deleted_at.is_(None),
            )
            .first()
        )
        if not client:
            raise HTTPException(status_code=404, detail="Client not found")
    elif payload.client_id is not None:
        raise HTTPException(
            status_code=422, detail="client_id is only valid for client_user accounts"
        )

    user = User(
        company_id=current_user.company_id,
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        driver_id=payload.driver_id,
        client_id=payload.client_id,
        email=payload.email,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/", response_model=list[UserResponse])
def list_users(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return db.query(User).filter(User.company_id == current_user.company_id).all()


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdate,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == user_id, User.company_id == current_user.company_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user
