# app/routers/truck.py
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.inspection import InspectionReport
from app.models.trip import Trip, TripSegment, TripStatus
from app.models.truck import Truck, TruckStatus
from app.models.user import User
from app.schemas.common import Page
from app.schemas.dispatch import ScheduleItem
from app.schemas.inspection import InspectionReportResponse
from app.schemas.truck import TruckCreate, TruckResponse, TruckUpdate
from app.services.crud import apply_sort, commit_or_conflict, paginate
from app.services.dispatch import upcoming_segments

router = APIRouter(prefix="/trucks", tags=["Trucks"])

SORT_MAP = {
    "created_at": Truck.created_at,
    "updated_at": Truck.updated_at,
    "plate_number": Truck.plate_number,
    "year": Truck.year,
    "current_odometer_km": Truck.current_odometer_km,
}

DUPLICATE_MSG = "A truck with this plate number already exists in your company"


def _scoped(db: Session, user: User):
    return db.query(Truck).filter(
        Truck.company_id == user.company_id, Truck.deleted_at.is_(None)
    )


def _get_or_404(truck_id: int, db: Session, user: User) -> Truck:
    truck = _scoped(db, user).filter(Truck.id == truck_id).first()
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    return truck


@router.get("/", response_model=Page[TruckResponse])
def list_trucks(
    status: TruckStatus | None = None,
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = "created_at",
    order: Literal["asc", "desc"] = "desc",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _scoped(db, current_user)
    if status is not None:
        query = query.filter(Truck.status == status)
    if q:
        pattern = f"%{q}%"
        query = query.filter(
            or_(
                Truck.plate_number.ilike(pattern),
                Truck.model.ilike(pattern),
                Truck.manufacturer.ilike(pattern),
            )
        )
    query = apply_sort(query, SORT_MAP, sort, order)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/", response_model=TruckResponse, status_code=201)
def create_truck(
    payload: TruckCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = Truck(**payload.model_dump(), company_id=current_user.company_id)
    db.add(truck)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(truck)
    return truck


@router.get("/{truck_id}", response_model=TruckResponse)
def get_truck(
    truck_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_404(truck_id, db, current_user)


@router.get("/{truck_id}/schedule", response_model=list[ScheduleItem])
def truck_schedule(
    truck_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    truck = _get_or_404(truck_id, db, current_user)
    segments = upcoming_segments(db, current_user.company_id, truck_id=truck.id)
    return [ScheduleItem.from_segment(s) for s in segments]


@router.get("/{truck_id}/inspections", response_model=Page[InspectionReportResponse])
def truck_inspections(
    truck_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    truck = _get_or_404(truck_id, db, current_user)
    query = (
        db.query(InspectionReport)
        .filter(InspectionReport.truck_id == truck.id)
        .order_by(InspectionReport.signed_at.desc())
    )
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.patch("/{truck_id}", response_model=TruckResponse)
def update_truck(
    truck_id: int,
    payload: TruckUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = _get_or_404(truck_id, db, current_user)
    data = payload.model_dump(exclude_unset=True)
    new_odometer = data.get("current_odometer_km")
    if (
        new_odometer is not None
        and truck.current_odometer_km is not None
        and new_odometer < truck.current_odometer_km
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Odometer cannot go backwards (current: {truck.current_odometer_km} km)",
        )
    for field, value in data.items():
        setattr(truck, field, value)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(truck)
    return truck


@router.delete("/{truck_id}", status_code=204)
def delete_truck(
    truck_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = _get_or_404(truck_id, db, current_user)
    active_ref = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.truck_id == truck.id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.in_([TripStatus.planned, TripStatus.in_progress]),
        )
        .first()
    )
    if active_ref:
        raise HTTPException(
            status_code=409,
            detail=f"Truck is assigned to active trip {active_ref.trip_id} and cannot be deleted",
        )
    truck.deleted_at = func.now()
    db.commit()
