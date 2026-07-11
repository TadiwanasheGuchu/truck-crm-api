# app/services/dispatch.py
"""Trip lifecycle rules: transitions, event log, reference numbers, conflicts."""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.driver import Driver, DriverStatus
from app.models.notification import NotificationEvent
from app.models.trip import (
    SegmentStatus,
    Trip,
    TripEvent,
    TripEventType,
    TripSegment,
    TripStatus,
)
from app.models.truck import Truck, TruckStatus
from app.services import fleet, notify

TRIP_TRANSITIONS: dict[TripStatus, set[TripStatus]] = {
    TripStatus.planned: {TripStatus.in_progress, TripStatus.cancelled},
    TripStatus.in_progress: {TripStatus.completed, TripStatus.cancelled},
    TripStatus.completed: set(),
    TripStatus.cancelled: set(),
}

SEGMENT_TRANSITIONS: dict[SegmentStatus, set[SegmentStatus]] = {
    SegmentStatus.pending: {SegmentStatus.assigned},
    SegmentStatus.assigned: {SegmentStatus.in_transit},
    SegmentStatus.in_transit: {SegmentStatus.completed},
    SegmentStatus.completed: set(),
}

ACTIVE_SEGMENT_STATUSES = (SegmentStatus.assigned, SegmentStatus.in_transit)


def validate_transition(current, new, transitions) -> None:
    allowed = transitions[current]
    if new not in allowed:
        allowed_names = ", ".join(sorted(s.value for s in allowed)) or "none"
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot change status from '{current.value}' to '{new.value}'. "
                f"Allowed next states: {allowed_names}"
            ),
        )


def log_event(
    db: Session,
    trip_id: int,
    event_type: TripEventType,
    user_id: int | None,
    segment_id: int | None = None,
    old_value: str | None = None,
    new_value: str | None = None,
    note: str | None = None,
) -> TripEvent:
    event = TripEvent(
        trip_id=trip_id,
        segment_id=segment_id,
        user_id=user_id,
        event_type=event_type,
        old_value=old_value,
        new_value=new_value,
        note=note,
    )
    db.add(event)
    return event


def next_reference_number(db: Session, company_id: int) -> str:
    year = datetime.now(UTC).year
    prefix = f"TRP-{year}-"
    latest = (
        db.query(Trip.reference_number)
        .filter(Trip.company_id == company_id, Trip.reference_number.like(f"{prefix}%"))
        .order_by(Trip.reference_number.desc())
        .first()
    )
    seq = 1
    if latest:
        try:
            seq = int(latest[0].removeprefix(prefix)) + 1
        except ValueError:
            seq = 1
    return f"{prefix}{seq:04d}"


def segment_window(segment: TripSegment):
    start = segment.departure_time or segment.pickup_window_start
    end = segment.arrival_time or segment.delivery_window_end
    return start, end


def _as_utc(dt: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes while query params may be tz-aware;
    # normalise so the two are always comparable.
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def windows_overlap(a_start, a_end, b_start, b_end) -> bool:
    # A missing bound is treated as open-ended: we cannot prove the two
    # segments don't overlap, so they conflict.
    a_start, a_end = _as_utc(a_start), _as_utc(a_end)
    b_start, b_end = _as_utc(b_start), _as_utc(b_end)
    if a_start is not None and b_end is not None and a_start >= b_end:
        return False
    if b_start is not None and a_end is not None and b_start >= a_end:
        return False
    return True


def find_booking_conflict(
    db: Session,
    company_id: int,
    truck_id: int | None,
    driver_id: int | None,
    segment: TripSegment,
) -> TripSegment | None:
    """Return a segment on another trip that already holds this truck or driver
    during an overlapping window. Segments of the same trip run in sequence and
    never conflict with each other."""
    if truck_id is None and driver_id is None:
        return None

    resource_filters = []
    if truck_id is not None:
        resource_filters.append(TripSegment.truck_id == truck_id)
    if driver_id is not None:
        resource_filters.append(TripSegment.driver_id == driver_id)

    candidates = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
            TripSegment.trip_id != segment.trip_id,
            TripSegment.id != segment.id,
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
            or_(*resource_filters),
        )
        .all()
    )

    start, end = segment_window(segment)
    for other in candidates:
        o_start, o_end = segment_window(other)
        if windows_overlap(start, end, o_start, o_end):
            return other
    return None


def check_assignment_eligibility(
    db: Session,
    company_id: int,
    truck_id: int,
    driver_id: int,
    override_compliance: bool = False,
):
    """Validate truck/driver exist in the company and are fit for assignment."""
    truck = (
        db.query(Truck)
        .filter(Truck.id == truck_id, Truck.company_id == company_id, Truck.deleted_at.is_(None))
        .first()
    )
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    if truck.status != TruckStatus.active:
        raise HTTPException(
            status_code=409, detail=f"Truck {truck.plate_number} is {truck.status.value}"
        )
    driver = (
        db.query(Driver)
        .filter(
            Driver.id == driver_id,
            Driver.company_id == company_id,
            Driver.deleted_at.is_(None),
        )
        .first()
    )
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    if driver.status == DriverStatus.inactive:
        raise HTTPException(status_code=409, detail=f"Driver {driver.full_name} is inactive")

    if not override_compliance:
        expired = fleet.expired_critical_documents(db, company_id, truck_id=truck.id)
        expired += fleet.expired_critical_documents(db, company_id, driver_id=driver.id)
        if expired:
            details = ", ".join(f"{t.value} expired {d.isoformat()}" for t, d in expired)
            raise HTTPException(
                status_code=409,
                detail=f"Assignment blocked by expired compliance documents: {details}",
            )
    return truck, driver


def raise_on_booking_conflict(db: Session, company_id, truck_id, driver_id, segment) -> None:
    conflict = find_booking_conflict(db, company_id, truck_id, driver_id, segment)
    if conflict:
        reference = conflict.trip.reference_number
        raise HTTPException(
            status_code=409,
            detail=(
                "Truck or driver already has an overlapping segment "
                f"on trip {reference} (segment {conflict.id})"
            ),
        )


def assign_segment(
    db: Session,
    segment: TripSegment,
    truck_id: int,
    driver_id: int,
    user_id: int,
    company_id: int,
    override_compliance: bool = False,
) -> None:
    """Attach truck+driver to a segment, mark it assigned, flip the driver on_trip."""
    _, driver = check_assignment_eligibility(
        db, company_id, truck_id, driver_id, override_compliance=override_compliance
    )
    raise_on_booking_conflict(db, company_id, truck_id, driver_id, segment)
    segment.truck_id = truck_id
    segment.driver_id = driver_id
    segment.status = SegmentStatus.assigned
    driver.status = DriverStatus.on_trip
    log_event(
        db,
        segment.trip_id,
        TripEventType.assigned,
        user_id,
        segment_id=segment.id,
        new_value=f"truck_id={truck_id} driver_id={driver_id}",
    )
    if override_compliance:
        log_event(
            db,
            segment.trip_id,
            TripEventType.override,
            user_id,
            segment_id=segment.id,
            note="compliance checks overridden by admin",
        )
    company = db.query(Company).filter(Company.id == company_id).first()
    for warning in fleet.hos_warnings(db, company, driver_id):
        log_event(
            db,
            segment.trip_id,
            TripEventType.note,
            user_id,
            segment_id=segment.id,
            note=f"HOS warning: {warning}",
        )
    notify.notify_users(
        db,
        company_id,
        notify.driver_users(db, company_id, driver_id),
        NotificationEvent.trip_assigned,
        title=f"New assignment: {segment.origin} -> {segment.destination}",
        body=(
            f"You have been assigned to trip {segment.trip.reference_number}, "
            f"segment {segment.sequence_order}: {segment.origin} -> "
            f"{segment.destination}."
        ),
        entity_type="trip_segment",
        entity_id=segment.id,
    )


def advance_truck_odometer(db: Session, segment: TripSegment) -> None:
    """Roll the truck's odometer forward by the completed segment's distance."""
    if segment.truck_id is None or not segment.distance_km:
        return
    truck = db.query(Truck).filter(Truck.id == segment.truck_id).first()
    if truck:
        truck.current_odometer_km = (truck.current_odometer_km or 0) + segment.distance_km


def release_driver_if_idle(db: Session, driver_id: int | None, exclude_segment_id: int) -> None:
    """Put a driver back to 'available' when no other segment still holds them."""
    if driver_id is None:
        return
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver or driver.status != DriverStatus.on_trip:
        return
    still_busy = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.driver_id == driver_id,
            TripSegment.id != exclude_segment_id,
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
        )
        .first()
    )
    if not still_busy:
        driver.status = DriverStatus.available


def upcoming_segments(
    db: Session,
    company_id: int,
    driver_id: int | None = None,
    truck_id: int | None = None,
) -> list[TripSegment]:
    """Non-completed segments on active trips for a driver or truck, soonest first."""
    query = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
            TripSegment.status != SegmentStatus.completed,
        )
    )
    if driver_id is not None:
        query = query.filter(TripSegment.driver_id == driver_id)
    if truck_id is not None:
        query = query.filter(TripSegment.truck_id == truck_id)
    return query.order_by(
        func.coalesce(TripSegment.departure_time, TripSegment.pickup_window_start),
        TripSegment.trip_id,
        TripSegment.sequence_order,
    ).all()


def derive_trip_status(db: Session, trip: Trip, user_id: int | None) -> None:
    """Keep the trip status consistent with its segments after a segment change."""
    statuses = [s.status for s in trip.segments]
    if not statuses:
        return
    if trip.overall_status == TripStatus.planned and SegmentStatus.in_transit in statuses:
        _set_trip_status(db, trip, TripStatus.in_progress, user_id)
    elif trip.overall_status in (TripStatus.planned, TripStatus.in_progress) and all(
        s == SegmentStatus.completed for s in statuses
    ):
        if trip.overall_status == TripStatus.planned:
            _set_trip_status(db, trip, TripStatus.in_progress, user_id)
        _set_trip_status(db, trip, TripStatus.completed, user_id)


def notify_shipment_status(db: Session, trip: Trip, new_status: TripStatus) -> None:
    """Customer-facing shipment updates to the client's portal users."""
    shipment_events = {
        TripStatus.in_progress: (
            NotificationEvent.shipment_picked_up,
            f"Shipment {trip.reference_number} picked up",
            f"Your shipment {trip.reference_number} is on the road.",
        ),
        TripStatus.completed: (
            NotificationEvent.shipment_delivered,
            f"Shipment {trip.reference_number} delivered",
            f"Your shipment {trip.reference_number} has been delivered.",
        ),
    }
    if new_status not in shipment_events:
        return
    event, title, body = shipment_events[new_status]
    notify.notify_users(
        db,
        trip.company_id,
        notify.client_users(db, trip.company_id, trip.client_id),
        event,
        title=title,
        body=body,
        entity_type="trip",
        entity_id=trip.id,
        dedupe_key=f"shipment:{trip.id}:{event.value}",
    )


def _set_trip_status(db: Session, trip: Trip, new_status: TripStatus, user_id: int | None):
    old = trip.overall_status
    trip.overall_status = new_status
    log_event(
        db,
        trip.id,
        TripEventType.status_changed,
        user_id,
        old_value=old.value,
        new_value=new_status.value,
        note="auto-derived from segment statuses",
    )
    if new_status == TripStatus.completed:
        notify.notify_users(
            db,
            trip.company_id,
            notify.dispatch_staff(db, trip.company_id),
            NotificationEvent.trip_completed,
            title=f"Trip {trip.reference_number} completed",
            body=f"All segments of trip {trip.reference_number} are completed.",
            entity_type="trip",
            entity_id=trip.id,
        )
    notify_shipment_status(db, trip, new_status)


def cancel_trip_assignments(db: Session, trip: Trip, user_id: int | None) -> None:
    """Cancelling a trip releases every truck/driver still held by its segments."""
    for segment in trip.segments:
        if segment.status in ACTIVE_SEGMENT_STATUSES:
            release_driver_if_idle(db, segment.driver_id, segment.id)
            log_event(
                db,
                trip.id,
                TripEventType.unassigned,
                user_id,
                segment_id=segment.id,
                old_value=f"truck_id={segment.truck_id} driver_id={segment.driver_id}",
                note="released by trip cancellation",
            )
