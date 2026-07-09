# app/routers/client.py
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.client import Client
from app.models.trip import Trip, TripStatus
from app.models.user import User
from app.schemas.client import ClientCreate, ClientResponse, ClientUpdate
from app.schemas.common import Page
from app.services.crud import apply_sort, commit_or_conflict, paginate

router = APIRouter(prefix="/clients", tags=["Clients"])

SORT_MAP = {
    "created_at": Client.created_at,
    "updated_at": Client.updated_at,
    "company_name": Client.company_name,
}

DUPLICATE_MSG = "A client with this name already exists in your company"


def _scoped(db: Session, user: User):
    return db.query(Client).filter(
        Client.company_id == user.company_id, Client.deleted_at.is_(None)
    )


def _get_or_404(client_id: int, db: Session, user: User) -> Client:
    client = _scoped(db, user).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


@router.get("/", response_model=Page[ClientResponse])
def list_clients(
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = "created_at",
    order: Literal["asc", "desc"] = "desc",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _scoped(db, current_user)
    if q:
        pattern = f"%{q}%"
        query = query.filter(
            or_(Client.company_name.ilike(pattern), Client.contact_person.ilike(pattern))
        )
    query = apply_sort(query, SORT_MAP, sort, order)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/", response_model=ClientResponse, status_code=201)
def create_client(
    payload: ClientCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    client = Client(**payload.model_dump(), company_id=current_user.company_id)
    db.add(client)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(client)
    return client


@router.get("/{client_id}", response_model=ClientResponse)
def get_client(
    client_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_404(client_id, db, current_user)


@router.patch("/{client_id}", response_model=ClientResponse)
def update_client(
    client_id: int,
    payload: ClientUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    client = _get_or_404(client_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(client, field, value)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(client)
    return client


@router.delete("/{client_id}", status_code=204)
def delete_client(
    client_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    client = _get_or_404(client_id, db, current_user)
    active_trip = (
        db.query(Trip)
        .filter(
            Trip.client_id == client.id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.in_([TripStatus.planned, TripStatus.in_progress]),
        )
        .first()
    )
    if active_trip:
        raise HTTPException(
            status_code=409,
            detail=f"Client has active trip {active_trip.id} and cannot be deleted",
        )
    client.deleted_at = func.now()
    db.commit()
