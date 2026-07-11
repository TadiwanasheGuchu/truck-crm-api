# app/routers/trip.py
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.integrations.geo import enrich_segment_geo
from app.models.client import Client
from app.models.notification import NotificationEvent
from app.models.trip import (
    SegmentStatus,
    Trip,
    TripEvent,
    TripEventType,
    TripSegment,
    TripStatus,
)
from app.models.user import User, UserRole
from app.schemas.common import Page
from app.schemas.trip import (
    CheckCallCreate,
    SegmentAssignRequest,
    SegmentStatusUpdate,
    TripCreate,
    TripEventResponse,
    TripResponse,
    TripSegmentCreate,
    TripSegmentResponse,
    TripSegmentUpdate,
    TripStatusUpdate,
    TripUpdate,
)
from app.services import billing, dispatch, notify
from app.services.crud import apply_sort, commit_or_conflict, paginate

router = APIRouter(prefix="/trips", tags=["Trips"])

SORT_MAP = {
    "created_at": Trip.created_at,
    "updated_at": Trip.updated_at,
    "reference_number": Trip.reference_number,
}

REFERENCE_CONFLICT_MSG = "Could not allocate a unique trip reference; please retry"


def _scoped(db: Session, user: User):
    # TripResponse exposes computed route/client fields; eager-load so list
    # pages stay at a constant query count
    return (
        db.query(Trip)
        .options(selectinload(Trip.segments), selectinload(Trip.client))
        .filter(Trip.company_id == user.company_id, Trip.deleted_at.is_(None))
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


@router.get("/", response_model=Page[TripResponse])
def list_trips(
    status: TripStatus | None = None,
    client_id: int | None = None,
    driver_id: int | None = None,
    truck_id: int | None = None,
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
    if driver_id is not None or truck_id is not None:
        segment_match = db.query(TripSegment.id).filter(TripSegment.trip_id == Trip.id)
        if driver_id is not None:
            segment_match = segment_match.filter(TripSegment.driver_id == driver_id)
        if truck_id is not None:
            segment_match = segment_match.filter(TripSegment.truck_id == truck_id)
        query = query.filter(segment_match.exists())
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
    trip = Trip(
        **payload.model_dump(),
        company_id=current_user.company_id,
        reference_number=dispatch.next_reference_number(db, current_user.company_id),
    )
    # client-wide default rate prices the trip when no rate was given
    if trip.rate_amount is None:
        default_rate = billing.resolve_client_rate(
            db, current_user.company_id, trip.client_id
        )
        if default_rate:
            trip.rate_amount = default_rate.rate_amount
            trip.rate_type = default_rate.rate_type
    db.add(trip)
    db.flush()
    dispatch.log_event(db, trip.id, TripEventType.created, current_user.id)
    notify.notify_users(
        db,
        current_user.company_id,
        notify.client_users(db, current_user.company_id, trip.client_id),
        NotificationEvent.shipment_booked,
        title=f"Shipment {trip.reference_number} booked",
        body=f"Your shipment {trip.reference_number} has been booked.",
        entity_type="trip",
        entity_id=trip.id,
    )
    overdue = billing.overdue_invoices(db, current_user.company_id, trip.client_id)
    if overdue:
        outstanding = sum(billing.invoice_balance(inv) for inv in overdue)
        dispatch.log_event(
            db,
            trip.id,
            TripEventType.note,
            current_user.id,
            note=(
                f"Credit warning: client has {len(overdue)} overdue invoice(s), "
                f"{outstanding} outstanding"
            ),
        )
    commit_or_conflict(db, REFERENCE_CONFLICT_MSG)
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


@router.patch("/{trip_id}/status", response_model=TripResponse)
def change_trip_status(
    trip_id: int,
    payload: TripStatusUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    dispatch.validate_transition(
        trip.overall_status, payload.status, dispatch.TRIP_TRANSITIONS
    )
    if payload.status == TripStatus.completed:
        unfinished = [s for s in trip.segments if s.status != SegmentStatus.completed]
        if unfinished:
            raise HTTPException(
                status_code=409,
                detail=f"{len(unfinished)} segment(s) are not completed yet",
            )
    old = trip.overall_status
    trip.overall_status = payload.status
    if payload.status == TripStatus.cancelled:
        dispatch.cancel_trip_assignments(db, trip, current_user.id)
    dispatch.log_event(
        db,
        trip.id,
        TripEventType.status_changed,
        current_user.id,
        old_value=old.value,
        new_value=payload.status.value,
    )
    dispatch.notify_shipment_status(db, trip, payload.status)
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


@router.post("/{trip_id}/duplicate", response_model=TripResponse, status_code=201)
def duplicate_trip(
    trip_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Clone a trip and its route for a recurring lane: same client, cargo and rate
    details, segments unassigned with fresh dates to be filled in."""
    source = _get_trip_or_404(trip_id, db, current_user)
    clone = Trip(
        company_id=source.company_id,
        client_id=source.client_id,
        reference_number=dispatch.next_reference_number(db, current_user.company_id),
        cargo_description=source.cargo_description,
        cargo_weight_kg=source.cargo_weight_kg,
        cargo_type=source.cargo_type,
        special_instructions=source.special_instructions,
        rate_amount=source.rate_amount,
        rate_type=source.rate_type,
        currency=source.currency,
    )
    db.add(clone)
    db.flush()
    for segment in source.segments:
        db.add(
            TripSegment(
                trip_id=clone.id,
                origin=segment.origin,
                destination=segment.destination,
                sequence_order=segment.sequence_order,
                distance_km=segment.distance_km,
                notes=segment.notes,
            )
        )
    dispatch.log_event(
        db,
        clone.id,
        TripEventType.created,
        current_user.id,
        note=f"duplicated from {source.reference_number}",
    )
    commit_or_conflict(db, REFERENCE_CONFLICT_MSG)
    db.refresh(clone)
    return clone


@router.post("/{trip_id}/check-call", response_model=TripEventResponse, status_code=201)
def create_check_call(
    trip_id: int,
    payload: CheckCallCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    if current_user.role == UserRole.driver:
        on_trip = any(s.driver_id == current_user.driver_id for s in trip.segments)
        if not on_trip:
            raise HTTPException(
                status_code=403, detail="You are not assigned to this trip"
            )
    event = dispatch.log_event(
        db,
        trip.id,
        TripEventType.check_call,
        current_user.id,
        new_value=payload.location,
        note=payload.note,
    )
    db.commit()
    db.refresh(event)
    return event


@router.get("/{trip_id}/events", response_model=list[TripEventResponse])
def list_trip_events(
    trip_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    return (
        db.query(TripEvent)
        .filter(TripEvent.trip_id == trip.id)
        .order_by(TripEvent.created_at, TripEvent.id)
        .all()
    )


# ---------- segments ----------


@router.post("/segments/", response_model=TripSegmentResponse, status_code=201)
def create_segment(
    payload: TripSegmentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(payload.trip_id, db, current_user)
    if trip.overall_status in (TripStatus.completed, TripStatus.cancelled):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot add segments to a {trip.overall_status.value} trip",
        )

    data = payload.model_dump()
    truck_id = data.pop("truck_id")
    driver_id = data.pop("driver_id")
    segment = TripSegment(**data)
    # geocode endpoints / auto-fill distance when a geo provider is configured
    enrich_segment_geo(segment)
    db.add(segment)
    db.flush()
    # a lane rate for this origin/destination prices a still-unpriced trip
    if trip.rate_amount is None:
        lane_rate = billing.resolve_client_rate(
            db, current_user.company_id, trip.client_id, segment.origin,
            segment.destination,
        )
        if lane_rate:
            trip.rate_amount = lane_rate.rate_amount
            trip.rate_type = lane_rate.rate_type
    if truck_id is not None and driver_id is not None:
        dispatch.assign_segment(
            db, segment, truck_id, driver_id, current_user.id, current_user.company_id
        )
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


@router.patch("/segments/{segment_id}", response_model=TripSegmentResponse)
def update_segment(
    segment_id: int,
    payload: TripSegmentUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(segment, field, value)
    db.commit()
    db.refresh(segment)
    return segment


@router.patch("/segments/{segment_id}/status", response_model=TripSegmentResponse)
def change_segment_status(
    segment_id: int,
    payload: SegmentStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    if current_user.role == UserRole.driver and segment.driver_id != current_user.driver_id:
        raise HTTPException(
            status_code=403, detail="Drivers can only update their own segments"
        )
    dispatch.validate_transition(
        segment.status, payload.status, dispatch.SEGMENT_TRANSITIONS
    )

    if payload.status == SegmentStatus.assigned:
        if segment.truck_id is None or segment.driver_id is None:
            raise HTTPException(
                status_code=409,
                detail="Assign a truck and driver first (POST .../assign)",
            )
        dispatch.assign_segment(
            db,
            segment,
            segment.truck_id,
            segment.driver_id,
            current_user.id,
            current_user.company_id,
        )
    else:
        old = segment.status
        segment.status = payload.status
        if payload.status == SegmentStatus.completed:
            dispatch.release_driver_if_idle(db, segment.driver_id, segment.id)
            dispatch.advance_truck_odometer(db, segment)
        dispatch.log_event(
            db,
            segment.trip_id,
            TripEventType.status_changed,
            current_user.id,
            segment_id=segment.id,
            old_value=old.value,
            new_value=payload.status.value,
        )

    dispatch.derive_trip_status(db, segment.trip, current_user.id)
    db.commit()
    db.refresh(segment)
    return segment


@router.post("/segments/{segment_id}/assign", response_model=TripSegmentResponse)
def assign_segment(
    segment_id: int,
    payload: SegmentAssignRequest,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    if segment.status != SegmentStatus.pending:
        raise HTTPException(
            status_code=409,
            detail=f"Only pending segments can be assigned (current: {segment.status.value})",
        )
    if payload.override_compliance and current_user.role != UserRole.admin:
        raise HTTPException(
            status_code=403, detail="Only admins can override compliance checks"
        )
    dispatch.assign_segment(
        db, segment, payload.truck_id, payload.driver_id, current_user.id,
        current_user.company_id, override_compliance=payload.override_compliance,
    )
    db.commit()
    db.refresh(segment)
    return segment


@router.post("/segments/{segment_id}/unassign", response_model=TripSegmentResponse)
def unassign_segment(
    segment_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    segment = _get_segment_or_404(segment_id, db, current_user)
    if segment.status != SegmentStatus.assigned:
        raise HTTPException(
            status_code=409,
            detail=f"Only assigned segments can be unassigned (current: {segment.status.value})",
        )
    old_value = f"truck_id={segment.truck_id} driver_id={segment.driver_id}"
    dispatch.release_driver_if_idle(db, segment.driver_id, segment.id)
    segment.truck_id = None
    segment.driver_id = None
    segment.status = SegmentStatus.pending
    dispatch.log_event(
        db,
        segment.trip_id,
        TripEventType.unassigned,
        current_user.id,
        segment_id=segment.id,
        old_value=old_value,
    )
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
    dispatch.release_driver_if_idle(db, segment.driver_id, segment.id)
    db.delete(segment)
    db.commit()
