# app/routers/dispatch.py
from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.driver import Driver, DriverStatus
from app.models.trip import Trip, TripEvent, TripEventType, TripSegment, TripStatus
from app.models.truck import Truck, TruckStatus
from app.models.user import User
from app.schemas.dispatch import AvailableResources, DispatchBoard
from app.services.dispatch import ACTIVE_SEGMENT_STATUSES, segment_window, windows_overlap

router = APIRouter(prefix="/dispatch", tags=["Dispatch"])


@router.get("/board", response_model=DispatchBoard)
def dispatch_board(
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Everything a dispatch screen needs in one call: active trips by status,
    unassigned segments, and trips with no documents attached yet."""
    active = (
        db.query(Trip)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.in_([TripStatus.planned, TripStatus.in_progress]),
        )
        .order_by(Trip.created_at)
        .all()
    )
    planned = [t for t in active if t.overall_status == TripStatus.planned]
    in_progress = [t for t in active if t.overall_status == TripStatus.in_progress]

    unassigned = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.in_([TripStatus.planned, TripStatus.in_progress]),
            TripSegment.driver_id.is_(None),
        )
        .order_by(TripSegment.pickup_window_start, TripSegment.id)
        .all()
    )

    documented_trip_ids = {
        row[0]
        for row in db.query(TripEvent.trip_id)
        .filter(TripEvent.event_type == TripEventType.document_added)
        .distinct()
        .all()
    }
    missing_documents = [t for t in active if t.id not in documented_trip_ids]

    return DispatchBoard(
        planned=planned,
        in_progress=in_progress,
        unassigned_segments=unassigned,
        missing_documents=missing_documents,
    )


@router.get("/available", response_model=AvailableResources)
def available_resources(
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Trucks and drivers free to take a segment in the given time window."""
    busy_segments = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
        )
        .all()
    )
    busy_truck_ids, busy_driver_ids = set(), set()
    for segment in busy_segments:
        seg_start, seg_end = segment_window(segment)
        if windows_overlap(window_start, window_end, seg_start, seg_end):
            if segment.truck_id is not None:
                busy_truck_ids.add(segment.truck_id)
            if segment.driver_id is not None:
                busy_driver_ids.add(segment.driver_id)

    trucks = (
        db.query(Truck)
        .filter(
            Truck.company_id == current_user.company_id,
            Truck.deleted_at.is_(None),
            Truck.status == TruckStatus.active,
            Truck.id.notin_(busy_truck_ids) if busy_truck_ids else True,
        )
        .order_by(Truck.plate_number)
        .all()
    )
    drivers = (
        db.query(Driver)
        .filter(
            Driver.company_id == current_user.company_id,
            Driver.deleted_at.is_(None),
            Driver.status.notin_([DriverStatus.inactive]),
            Driver.id.notin_(busy_driver_ids) if busy_driver_ids else True,
        )
        .order_by(Driver.full_name)
        .all()
    )
    return AvailableResources(
        window_start=window_start,
        window_end=window_end,
        trucks=trucks,
        drivers=drivers,
    )
