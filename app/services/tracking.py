# app/services/tracking.py
"""Location ingest, geofencing, ETA math, retention, and telematics sync."""
import base64
import hashlib
import logging
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.geo import haversine_km
from app.integrations.telematics import get_telematics_provider
from app.models.driver import Driver
from app.models.duty import DutyLog, DutyStatus
from app.models.notification import NotificationEvent
from app.models.tracking import LocationPing, PingSource, TelematicsConfig
from app.models.trip import (
    Trip,
    TripEvent,
    TripEventType,
    TripSegment,
    TripStatus,
)
from app.models.truck import Truck
from app.services import notify
from app.services.dispatch import ACTIVE_SEGMENT_STATUSES, log_event

logger = logging.getLogger("truck_crm.tracking")

DEFAULT_SPEED_KPH = 60.0
ROAD_FACTOR = 1.3


# ---------- credentials ----------


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(encrypted: str) -> str:
    return _fernet().decrypt(encrypted.encode()).decode()


# ---------- ping ingest ----------


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def active_segment_for_truck(db: Session, truck_id: int) -> TripSegment | None:
    return (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.truck_id == truck_id,
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
        )
        .order_by(TripSegment.id)
        .first()
    )


def ingest_pings(
    db: Session,
    company_id: int,
    truck: Truck,
    pings: list[dict],
    user_id: int | None,
    source: PingSource = PingSource.driver_app,
) -> tuple[int, int]:
    """Insert a batch of pings, skipping (truck, recorded_at) duplicates.
    Returns (accepted, skipped). Geofence events fire on accepted pings."""
    if not pings:
        return 0, 0
    wanted = [p["recorded_at"] for p in pings]
    existing = {
        _as_utc(row[0])
        for row in db.query(LocationPing.recorded_at)
        .filter(
            LocationPing.truck_id == truck.id,
            LocationPing.recorded_at.in_(wanted),
        )
        .all()
    }

    segment = active_segment_for_truck(db, truck.id)
    accepted = 0
    seen: set[datetime] = set()
    latest = None
    for ping in sorted(pings, key=lambda p: p["recorded_at"]):
        recorded_at = _as_utc(ping["recorded_at"])
        if recorded_at in existing or recorded_at in seen:
            continue
        seen.add(recorded_at)
        row = LocationPing(
            company_id=company_id,
            truck_id=truck.id,
            driver_id=ping.get("driver_id") or (segment.driver_id if segment else None),
            trip_segment_id=segment.id if segment else None,
            lat=ping["lat"],
            lng=ping["lng"],
            speed_kph=ping.get("speed_kph"),
            heading=ping.get("heading"),
            recorded_at=recorded_at,
            source=source,
        )
        db.add(row)
        accepted += 1
        latest = row

    if segment is not None and latest is not None:
        check_geofences(db, segment, latest, user_id)
    return accepted, len(pings) - accepted


def check_geofences(
    db: Session, segment: TripSegment, ping: LocationPing, user_id: int | None
) -> None:
    """Auto check-calls when the truck enters the origin/destination radius."""
    fences = [
        ("origin", segment.origin_lat, segment.origin_lng, "Arrived at pickup (auto)"),
        (
            "destination",
            segment.destination_lat,
            segment.destination_lng,
            "Arrived at delivery (auto)",
        ),
    ]
    for _name, lat, lng, note in fences:
        if lat is None or lng is None:
            continue
        if haversine_km(ping.lat, ping.lng, lat, lng) > settings.GEOFENCE_RADIUS_KM:
            continue
        # one auto event per segment per fence
        already = (
            db.query(TripEvent)
            .filter(
                TripEvent.segment_id == segment.id,
                TripEvent.event_type == TripEventType.check_call,
                TripEvent.note == note,
            )
            .first()
        )
        if already:
            continue
        log_event(
            db,
            segment.trip_id,
            TripEventType.check_call,
            user_id,
            segment_id=segment.id,
            new_value=f"{ping.lat:.5f},{ping.lng:.5f}",
            note=note,
        )


# ---------- ETA ----------


def latest_ping(db: Session, truck_id: int) -> LocationPing | None:
    return (
        db.query(LocationPing)
        .filter(LocationPing.truck_id == truck_id)
        .order_by(LocationPing.recorded_at.desc())
        .first()
    )


def average_speed_kph(db: Session, truck_id: int, window_hours: float = 1.0) -> float:
    since = datetime.now(UTC) - timedelta(hours=window_hours)
    pings = (
        db.query(LocationPing)
        .filter(LocationPing.truck_id == truck_id, LocationPing.recorded_at >= since)
        .order_by(LocationPing.recorded_at)
        .all()
    )
    speeds = [p.speed_kph for p in pings if p.speed_kph]
    if speeds:
        return sum(speeds) / len(speeds)
    if len(pings) >= 2:
        distance = sum(
            haversine_km(a.lat, a.lng, b.lat, b.lng)
            for a, b in zip(pings, pings[1:], strict=False)
        )
        hours = (
            _as_utc(pings[-1].recorded_at) - _as_utc(pings[0].recorded_at)
        ).total_seconds() / 3600
        if hours > 0 and distance > 0:
            return distance / hours
    return DEFAULT_SPEED_KPH


def segment_eta(db: Session, segment: TripSegment) -> dict | None:
    """Remaining road distance / recent average speed. None when the segment
    has no destination coordinates or its truck has no pings yet."""
    if segment.destination_lat is None or segment.destination_lng is None:
        return None
    if segment.truck_id is None:
        return None
    position = latest_ping(db, segment.truck_id)
    if position is None:
        return None
    remaining = (
        haversine_km(
            position.lat, position.lng, segment.destination_lat, segment.destination_lng
        )
        * ROAD_FACTOR
    )
    speed = average_speed_kph(db, segment.truck_id)
    hours = remaining / speed if speed > 0 else None
    eta = datetime.now(UTC) + timedelta(hours=hours) if hours is not None else None
    return {
        "segment_id": segment.id,
        "remaining_km": round(remaining, 1),
        "avg_speed_kph": round(speed, 1),
        "eta": eta,
        "position": {
            "lat": position.lat,
            "lng": position.lng,
            "recorded_at": position.recorded_at,
        },
    }


def late_trip_scan(db: Session) -> str:
    """One late alert per segment whose ETA slips past its delivery window."""
    alerts = 0
    segments = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.status.in_(ACTIVE_SEGMENT_STATUSES),
            TripSegment.delivery_window_end.isnot(None),
            TripSegment.destination_lat.isnot(None),
            Trip.deleted_at.is_(None),
            Trip.overall_status.notin_([TripStatus.cancelled, TripStatus.completed]),
        )
        .all()
    )
    for segment in segments:
        estimate = segment_eta(db, segment)
        if estimate is None or estimate["eta"] is None:
            continue
        window_end = _as_utc(segment.delivery_window_end)
        if estimate["eta"] <= window_end:
            continue
        trip = segment.trip
        created = notify.notify_users(
            db,
            trip.company_id,
            notify.dispatch_staff(db, trip.company_id),
            NotificationEvent.trip_late,
            title=f"Trip {trip.reference_number} running late",
            body=(
                f"Segment {segment.origin} -> {segment.destination} ETA "
                f"{estimate['eta'].strftime('%Y-%m-%d %H:%M')} UTC is past the "
                f"delivery window ({window_end.strftime('%Y-%m-%d %H:%M')} UTC)."
            ),
            entity_type="trip_segment",
            entity_id=segment.id,
            dedupe_key=f"late:{segment.id}",
        )
        if created:
            log_event(
                db,
                trip.id,
                TripEventType.note,
                None,
                segment_id=segment.id,
                note="Late alert: ETA past delivery window",
            )
            alerts += 1
    db.commit()
    return f"{alerts} late alert(s)"


# ---------- retention ----------


def thin_location_pings(db: Session) -> str:
    """Past the retention window, keep one ping per truck per 15 minutes."""
    cutoff = datetime.now(UTC) - timedelta(days=settings.PING_RETENTION_DAYS)
    old = (
        db.query(LocationPing)
        .filter(LocationPing.recorded_at < cutoff)
        .order_by(LocationPing.truck_id, LocationPing.recorded_at)
        .all()
    )
    kept_buckets: set[tuple[int, str]] = set()
    deleted = 0
    for ping in old:
        recorded = _as_utc(ping.recorded_at)
        bucket = (
            ping.truck_id,
            recorded.strftime("%Y%m%d%H") + f"{recorded.minute // 15}",
        )
        if bucket in kept_buckets:
            db.delete(ping)
            deleted += 1
        else:
            kept_buckets.add(bucket)
    db.commit()
    return f"{deleted} ping(s) thinned"


# ---------- telematics sync ----------


def sync_company_telematics(db: Session, config: TelematicsConfig) -> dict:
    """Pull vehicle positions/odometers and HOS logs from the provider."""
    provider = get_telematics_provider(config.provider)
    token = decrypt_token(config.api_token_encrypted)
    since = _as_utc(config.last_synced_at) or datetime.now(UTC) - timedelta(days=1)

    pings_accepted = 0
    odometers = 0
    for state in provider.fetch_vehicle_states(token):
        truck = (
            db.query(Truck)
            .filter(
                Truck.company_id == config.company_id,
                Truck.telematics_id == state.external_id,
                Truck.deleted_at.is_(None),
            )
            .first()
        )
        if truck is None:
            continue
        accepted, _ = ingest_pings(
            db,
            config.company_id,
            truck,
            [
                {
                    "lat": state.lat,
                    "lng": state.lng,
                    "speed_kph": state.speed_kph,
                    "recorded_at": state.recorded_at,
                }
            ],
            user_id=None,
            source=PingSource.telematics,
        )
        pings_accepted += accepted
        if state.odometer_km is not None and (
            truck.current_odometer_km is None
            or state.odometer_km > truck.current_odometer_km
        ):
            truck.current_odometer_km = state.odometer_km
            odometers += 1

    duty_rows = 0
    for span in provider.fetch_duty_logs(token, since):
        driver = (
            db.query(Driver)
            .filter(
                Driver.company_id == config.company_id,
                Driver.telematics_id == span.driver_external_id,
                Driver.deleted_at.is_(None),
            )
            .first()
        )
        if driver is None:
            continue
        duplicate = (
            db.query(DutyLog)
            .filter(
                DutyLog.driver_id == driver.id,
                DutyLog.started_at == span.started_at,
                DutyLog.source == "telematics",
            )
            .first()
        )
        if duplicate:
            continue
        db.add(
            DutyLog(
                company_id=config.company_id,
                driver_id=driver.id,
                status=DutyStatus(span.status),
                started_at=span.started_at,
                ended_at=span.ended_at,
                source="telematics",
            )
        )
        duty_rows += 1

    config.last_synced_at = datetime.now(UTC)
    db.commit()
    return {
        "pings": pings_accepted,
        "odometers_updated": odometers,
        "duty_logs": duty_rows,
    }


def telematics_sync(db: Session) -> str:
    """Nightly job: sync every company with an enabled provider config."""
    configs = (
        db.query(TelematicsConfig).filter(TelematicsConfig.enabled.is_(True)).all()
    )
    synced = []
    for config in configs:
        try:
            result = sync_company_telematics(db, config)
            synced.append(f"company {config.company_id}: {result}")
        except Exception:
            logger.exception("telematics sync failed for company %s", config.company_id)
            db.rollback()
            synced.append(f"company {config.company_id}: FAILED")
    return "; ".join(synced) or "no enabled configs"
