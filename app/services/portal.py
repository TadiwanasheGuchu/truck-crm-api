# app/services/portal.py
"""Customer-facing views of a trip: sanitized, city-level, no internal data."""
from sqlalchemy.orm import Session

from app.models.trip import (
    SegmentStatus,
    Trip,
    TripEvent,
    TripEventType,
)
from app.services import tracking


def shipment_route(trip: Trip) -> tuple[str | None, str | None]:
    if not trip.segments:
        return None, None
    return trip.segments[0].origin, trip.segments[-1].destination


def _active_segment(trip: Trip):
    for segment in trip.segments:
        if segment.status in (SegmentStatus.assigned, SegmentStatus.in_transit):
            return segment
    return None


def shipment_live_status(db: Session, trip: Trip) -> tuple[dict | None, object]:
    """(approx_position, eta) for the active segment. Coordinates are rounded
    to ~city level — customers never see raw GPS."""
    segment = _active_segment(trip)
    if segment is None or segment.truck_id is None:
        return None, None
    ping = tracking.latest_ping(db, segment.truck_id)
    position = None
    if ping is not None:
        position = {
            "lat": round(ping.lat, 1),
            "lng": round(ping.lng, 1),
            "recorded_at": ping.recorded_at,
        }
    estimate = tracking.segment_eta(db, segment)
    eta = estimate["eta"] if estimate else None
    return position, eta


def tracking_timeline(db: Session, trip: Trip) -> list[dict]:
    """Customer-relevant events only, with friendly labels. No user ids, no
    internal notes, no financial data."""
    events = (
        db.query(TripEvent)
        .filter(TripEvent.trip_id == trip.id)
        .order_by(TripEvent.created_at, TripEvent.id)
        .all()
    )
    timeline: list[dict] = []
    for event in events:
        label = None
        if event.event_type == TripEventType.created:
            label = "Shipment booked"
        elif event.event_type == TripEventType.assigned:
            label = "Carrier assigned"
        elif event.event_type == TripEventType.status_changed:
            if event.segment_id is not None and event.new_value == "in_transit":
                label = "Picked up — in transit"
            elif event.segment_id is None and event.new_value == "completed":
                label = "Delivered"
            elif event.segment_id is None and event.new_value == "cancelled":
                label = "Cancelled"
        elif event.event_type == TripEventType.check_call:
            if event.note and event.note.startswith("Arrived at"):
                label = event.note.removesuffix(" (auto)")
            else:
                label = "Location update"
        elif event.event_type == TripEventType.document_added and event.new_value == "pod":
            label = "Proof of delivery uploaded"
        if label:
            timeline.append({"at": event.created_at, "label": label})
    return timeline
