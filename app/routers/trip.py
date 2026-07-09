# app/routers/trip.py
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.client import Client
from app.models.driver import Driver
from app.models.trip import SegmentStatus, Trip, TripSegment, TripStatus
from app.models.truck import Truck
from app.models.user import User
from app.schemas.common import Page
from app.schemas.trip import (
    TripCreate,
    TripResponse,
    TripSegmentCreate,
    TripSegmentResponse,
    TripSegmentUpdate,
    TripUpdate,
)
from app.services.crud import apply_sort, paginate

router = APIRouter(prefix="/trips", tags=["Trips"])

SORT_MAP = {
    "created_at": Trip.created_at,
    "updated_at": Trip.updated_at,
}


def _scoped(db: Session, user: User):
    return db.query(Trip).filter(
        Trip.company_id == user.company_id, Trip.deleted_at.is_(None)
    )


def _get_trip_or_404(trip_id: int, db: Session, user: User) -> Trip:
    trip = _scoped(db, user).filter(Trip.id == trip_id).first()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def _validate_client(client_id: int, db: Session, user: User) -> Client:
    client = (
        db.query(Client)
        .filter(
            Client.id == client_id,
            Client.company_id == user.company_id,
            Client.deleted_at.is_(None),
        )
        .first()
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return client


def _validate_truck_and_driver(
    truck_id: int | None, driver_id: int | None, db: Session, user: User
) -> None:
    if truck_id is not None:
        truck = (
            db.query(Truck)
            .filter(
                Truck.id == truck_id,
                Truck.company_id == user.company_id,
                Truck.deleted_at.is_(None),
            )
            .first()
        )
        if not truck:
            raise HTTPException(status_code=404, detail="Truck not found")
    if driver_id is not None:
        driver = (
            db.query(Driver)
            .filter(
                Driver.id == driver_id,
                Driver.company_id == user.company_id,
                Driver.deleted_at.is_(None),
            )
            .first()
        )
        if not driver:
            raise HTTPException(status_code=404, detail="Driver not found")


@router.get("/", response_model=Page[TripResponse])
def list_trips(
    status: TripStatus | None = None,
    client_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = "created_at",
    order: Literal["asc", "desc"] = "desc",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _scoped(db, current_user)
    if status is not None:
        query = query.filter(Trip.overall_status == status)
    if client_id is not None:
        query = query.filter(Trip.client_id == client_id)
    if date_from is not None:
        query = query.filter(Trip.created_at >= date_from)
    if date_to is not None:
        query = query.filter(Trip.created_at <= date_to)
    query = apply_sort(query, SORT_MAP, sort, order)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/", response_model=TripResponse, status_code=201)
def create_trip(
    payload: TripCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    _validate_client(payload.client_id, db, current_user)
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
    return _get_trip_or_404(trip_id, db, current_user)


@router.patch("/{trip_id}", response_model=TripResponse)
def update_trip(
    trip_id: int,
    payload: TripUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    data = payload.model_dump(exclude_unset=True)
    if "client_id" in data:
        _validate_client(data["client_id"], db, current_user)
    for field, value in data.items():
        setattr(trip, field, value)
    db.commit()
    db.refresh(trip)
    return trip


@router.delete("/{trip_id}", status_code=204)
def delete_trip(
    trip_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    if trip.overall_status == TripStatus.in_progress:
        raise HTTPException(
            status_code=409, detail="An in-progress trip cannot be deleted"
        )
    trip.deleted_at = func.now()
    db.commit()


@router.post("/segments/", response_model=TripSegmentResponse, status_code=201)
def create_segment(
    payload: TripSegmentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    _get_trip_or_404(payload.trip_id, db, current_user)
    _validate_truck_and_driver(payload.truck_id, payload.driver_id, db, current_user)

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
    _get_trip_or_404(trip_id, db, current_user)
    return (
        db.query(TripSegment)
        .filter(TripSegment.trip_id == trip_id)
        .order_by(TripSegment.sequence_order)
        .all()
    )


def _get_segment_or_404(segment_id: int, db: Session, user: User) -> TripSegment:
    segment = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.id == segment_id,
            Trip.company_id == user.company_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not segment:
        raise HTTPException(status_code=404, detail="Segment not found")
    return segment


@router.patch("/segments/{segment_id}", response_model=TripSegmentResponse)
def update_segment(
    segment_id: int,
    payload: TripSegmentUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    data = payload.model_dump(exclude_unset=True)
    _validate_truck_and_driver(data.get("truck_id"), data.get("driver_id"), db, current_user)
    for field, value in data.items():
        setattr(segment, field, value)
    db.commit()
    db.refresh(segment)
    return segment


@router.delete("/segments/{segment_id}", status_code=204)
def delete_segment(
    segment_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    if segment.status in (SegmentStatus.in_transit, SegmentStatus.completed):
        raise HTTPException(
            status_code=409,
            detail="A segment that is in transit or completed cannot be deleted",
        )
    db.delete(segment)
    db.commit()
