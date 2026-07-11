# app/routers/dispatch.py
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import and_, func
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.compliance import ComplianceDocType, ComplianceDocument
from app.models.driver import Driver, DriverStatus
from app.models.tracking import LocationPing
from app.models.trip import (
    SegmentStatus,
    Trip,
    TripEvent,
    TripEventType,
    TripSegment,
    TripStatus,
)
from app.models.truck import Truck, TruckStatus
from app.models.user import User
from app.schemas.dispatch import (
    AvailableResources,
    DispatchBoard,
    FleetPosition,
    FleetStatusItem,
    FleetTripInfo,
)
from app.services import tracking
from app.services.dispatch import ACTIVE_SEGMENT_STATUSES, segment_window, windows_overlap
from app.services.fleet import schedules_due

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


@router.get("/fleet", response_model=list[FleetStatusItem])
def fleet_status(
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Every truck's live picture in one call: current segment, driver, last
    position, ETA, and honest condition flags (maintenance due, insurance)."""
    company_id = current_user.company_id
    trucks = (
        db.query(Truck)
        .filter(Truck.company_id == company_id, Truck.deleted_at.is_(None))
        .order_by(Truck.plate_number)
        .all()
    )

    active_segments = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .options(selectinload(TripSegment.trip))
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
            TripSegment.truck_id.isnot(None),
        )
        .all()
    )
    segment_by_truck = {s.truck_id: s for s in active_segments}

    driver_ids = {s.driver_id for s in active_segments if s.driver_id}
    drivers = (
        {
            d.id: d.full_name
            for d in db.query(Driver).filter(Driver.id.in_(driver_ids)).all()
        }
        if driver_ids
        else {}
    )

    latest = (
        db.query(
            LocationPing.truck_id,
            func.max(LocationPing.recorded_at).label("recorded_at"),
        )
        .filter(LocationPing.company_id == company_id)
        .group_by(LocationPing.truck_id)
        .subquery()
    )
    pings = {
        p.truck_id: p
        for p in db.query(LocationPing)
        .join(
            latest,
            and_(
                LocationPing.truck_id == latest.c.truck_id,
                LocationPing.recorded_at == latest.c.recorded_at,
            ),
        )
        .all()
    }

    due_truck_ids = {
        schedule.truck_id for schedule, _reason in schedules_due(db, company_id)
    }
    today = datetime.now(UTC).date()
    insurance_days = {
        truck_id: (expires - today).days
        for truck_id, expires in db.query(
            ComplianceDocument.truck_id, func.max(ComplianceDocument.expires_at)
        )
        .filter(
            ComplianceDocument.company_id == company_id,
            ComplianceDocument.type == ComplianceDocType.insurance,
            ComplianceDocument.truck_id.isnot(None),
        )
        .group_by(ComplianceDocument.truck_id)
        .all()
    }

    items: list[FleetStatusItem] = []
    for truck in trucks:
        segment = segment_by_truck.get(truck.id)
        trip_info = None
        eta = None
        remaining = None
        if segment is not None:
            trip_info = FleetTripInfo(
                segment_id=segment.id,
                trip_id=segment.trip_id,
                trip_reference=segment.trip.reference_number,
                origin=segment.origin,
                destination=segment.destination,
                status=segment.status,
                distance_km=segment.distance_km,
                cargo_weight_kg=segment.trip.cargo_weight_kg,
                driver_name=drivers.get(segment.driver_id),
            )
            if segment.status == SegmentStatus.in_transit:
                estimate = tracking.segment_eta(db, segment)
                if estimate:
                    eta = estimate["eta"]
                    remaining = estimate["remaining_km"]
        ping = pings.get(truck.id)
        days_left = insurance_days.get(truck.id)
        items.append(
            FleetStatusItem(
                truck_id=truck.id,
                plate_number=truck.plate_number,
                truck_status=truck.status.value,
                capacity_kg=truck.capacity_kg,
                trip=trip_info,
                position=FleetPosition(
                    lat=ping.lat, lng=ping.lng, recorded_at=ping.recorded_at
                )
                if ping
                else None,
                eta=eta,
                remaining_km=remaining,
                maintenance_due=truck.id in due_truck_ids,
                insurance_days_left=days_left
                if days_left is not None and days_left <= 30
                else None,
            )
        )
    return items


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
