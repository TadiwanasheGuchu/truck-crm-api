# app/routers/trip.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.client import Client
from app.models.trip import Trip, TripSegment
from app.models.user import User
from app.schemas.trip import (
    TripCreate,
    TripResponse,
    TripSegmentCreate,
    TripSegmentResponse,
)

router = APIRouter(prefix="/trips", tags=["Trips"])


def _get_company_trip(trip_id: int, current_user: User, db: Session) -> Trip:
    trip = (
        db.query(Trip)
        .filter(Trip.id == trip_id, Trip.company_id == current_user.company_id)
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


@router.post("/", response_model=TripResponse, status_code=201)
def create_trip(
    payload: TripCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    client = (
        db.query(Client)
        .filter(Client.id == payload.client_id, Client.company_id == current_user.company_id)
        .first()
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    trip = Trip(**payload.model_dump(), company_id=current_user.company_id)
    db.add(trip)
    db.commit()
    db.refresh(trip)
    return trip


@router.get("/{trip_id}", response_model=TripResponse)
def get_trip(
    trip_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_company_trip(trip_id, current_user, db)


@router.post("/segments/", response_model=TripSegmentResponse, status_code=201)
def create_segment(
    payload: TripSegmentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    _get_company_trip(payload.trip_id, current_user, db)

    segment = TripSegment(**payload.model_dump())
    db.add(segment)
    db.commit()
    db.refresh(segment)
    return segment


@router.get("/{trip_id}/segments/", response_model=list[TripSegmentResponse])
def get_segments(
    trip_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_company_trip(trip_id, current_user, db)
    return db.query(TripSegment).filter(TripSegment.trip_id == trip_id).all()
