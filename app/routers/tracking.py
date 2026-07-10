# app/routers/tracking.py
"""Location ingest, live positions, dispatch updates (poll + WebSocket), ETA,
and per-company telematics provider configuration."""
import anyio
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import decode_token
from app.models.tracking import LocationPing, TelematicsConfig
from app.models.trip import Trip, TripEvent, TripSegment
from app.models.truck import Truck
from app.models.user import User, UserRole
from app.schemas.tracking import (
    PingBatch,
    PingBatchResult,
    PingResponse,
    SegmentEta,
    TelematicsConfigIn,
    TelematicsConfigOut,
    TelematicsSyncResult,
)
from app.schemas.trip import TripEventResponse
from app.services import tracking

router = APIRouter(tags=["Tracking"])


def _get_truck_or_404(truck_id: int, db: Session, user: User) -> Truck:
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
    return truck


@router.post("/tracking/pings", response_model=PingBatchResult, status_code=201)
def ingest_pings(
    payload: PingBatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Batch ingest — phones send bursts when signal returns. Idempotent on
    (truck, recorded_at): duplicates and re-sends are skipped, not errors."""
    truck = _get_truck_or_404(payload.truck_id, db, current_user)
    accepted, skipped = tracking.ingest_pings(
        db,
        current_user.company_id,
        truck,
        [p.model_dump() for p in payload.pings],
        user_id=current_user.id,
    )
    db.commit()
    return PingBatchResult(accepted=accepted, skipped=skipped)


@router.get("/trucks/{truck_id}/location", response_model=PingResponse)
def truck_location(
    truck_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    truck = _get_truck_or_404(truck_id, db, current_user)
    ping = tracking.latest_ping(db, truck.id)
    if ping is None:
        raise HTTPException(status_code=404, detail="No position reported yet")
    return ping


@router.get("/trips/{trip_id}/route", response_model=list[PingResponse])
def trip_route(
    trip_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    trip = (
        db.query(Trip)
        .filter(
            Trip.id == trip_id,
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    segment_ids = [s.id for s in trip.segments]
    if not segment_ids:
        return []
    return (
        db.query(LocationPing)
        .filter(LocationPing.trip_segment_id.in_(segment_ids))
        .order_by(LocationPing.recorded_at)
        .all()
    )


@router.get("/trips/segments/{segment_id}/eta", response_model=SegmentEta)
def segment_eta(
    segment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    segment = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.id == segment_id,
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not segment:
        raise HTTPException(status_code=404, detail="Segment not found")
    estimate = tracking.segment_eta(db, segment)
    if estimate is None:
        raise HTTPException(
            status_code=409,
            detail="ETA needs destination coordinates and at least one position ping",
        )
    return estimate


# ---------- dispatch updates: polling + WebSocket ----------


def collect_updates(
    db: Session, company_id: int, event_after: int, ping_after: int, limit: int = 200
):
    events = (
        db.query(TripEvent)
        .join(Trip, TripEvent.trip_id == Trip.id)
        .filter(Trip.company_id == company_id, TripEvent.id > event_after)
        .order_by(TripEvent.id)
        .limit(limit)
        .all()
    )
    pings = (
        db.query(LocationPing)
        .filter(
            LocationPing.company_id == company_id, LocationPing.id > ping_after
        )
        .order_by(LocationPing.id)
        .limit(limit)
        .all()
    )
    if events:
        event_after = events[-1].id
    if pings:
        ping_after = pings[-1].id
    return {
        "events": [
            TripEventResponse.model_validate(e).model_dump(mode="json") for e in events
        ],
        "positions": [
            PingResponse.model_validate(p).model_dump(mode="json") for p in pings
        ],
        "cursor": {"event_id": event_after, "ping_id": ping_after},
    }


@router.get("/dispatch/updates")
def dispatch_updates(
    event_after: int = Query(0, ge=0),
    ping_after: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Cursor-based polling fallback for clients that can't hold a socket."""
    return collect_updates(db, current_user.company_id, event_after, ping_after)


@router.websocket("/ws/dispatch")
async def ws_dispatch(
    websocket: WebSocket,
    token: str = Query(...),
    db: Session = Depends(get_db),
):
    """Company-scoped live feed for dispatch boards.

    Pushes new trip events and positions every WS_PUSH_INTERVAL_SECONDS; a
    client text message forces an immediate batch (sent even when empty)."""
    try:
        user_id = decode_token(token, expected_type="access")
    except jwt.InvalidTokenError:
        await websocket.close(code=4401)
        return
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active or user.role not in (
        UserRole.admin,
        UserRole.dispatcher,
    ):
        await websocket.close(code=4403)
        return

    await websocket.accept()
    start = collect_updates(db, user.company_id, 0, 0, limit=1_000_000)
    cursor = start["cursor"]
    await websocket.send_json({"type": "hello", "cursor": cursor})

    while True:
        forced = False
        try:
            with anyio.fail_after(settings.WS_PUSH_INTERVAL_SECONDS):
                await websocket.receive_text()
                forced = True
        except TimeoutError:
            pass
        except WebSocketDisconnect:
            return

        batch = collect_updates(
            db, user.company_id, cursor["event_id"], cursor["ping_id"]
        )
        cursor = batch["cursor"]
        if forced or batch["events"] or batch["positions"]:
            await websocket.send_json({"type": "updates", **batch})


# ---------- telematics configuration ----------


@router.put("/integrations/telematics", response_model=TelematicsConfigOut)
def configure_telematics(
    payload: TelematicsConfigIn,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    from app.integrations.telematics import PROVIDERS

    if payload.provider not in PROVIDERS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown provider. Available: {', '.join(sorted(PROVIDERS))}",
        )
    config = (
        db.query(TelematicsConfig)
        .filter(TelematicsConfig.company_id == current_user.company_id)
        .first()
    )
    if config is None:
        config = TelematicsConfig(company_id=current_user.company_id)
        db.add(config)
    config.provider = payload.provider
    config.api_token_encrypted = tracking.encrypt_token(payload.api_token)
    config.enabled = payload.enabled
    db.commit()
    db.refresh(config)
    return _config_out(config, payload.api_token)


def _config_out(config: TelematicsConfig, token: str | None = None) -> TelematicsConfigOut:
    if token is None:
        token = tracking.decrypt_token(config.api_token_encrypted)
    preview = token[:4] + "…" if len(token) > 4 else "…"
    return TelematicsConfigOut(
        provider=config.provider,
        enabled=config.enabled,
        last_synced_at=config.last_synced_at,
        token_preview=preview,
    )


@router.get("/integrations/telematics", response_model=TelematicsConfigOut)
def get_telematics_config(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    config = (
        db.query(TelematicsConfig)
        .filter(TelematicsConfig.company_id == current_user.company_id)
        .first()
    )
    if config is None:
        raise HTTPException(status_code=404, detail="No telematics provider configured")
    return _config_out(config)


@router.post("/integrations/telematics/sync", response_model=TelematicsSyncResult)
def sync_telematics_now(
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    config = (
        db.query(TelematicsConfig)
        .filter(
            TelematicsConfig.company_id == current_user.company_id,
            TelematicsConfig.enabled.is_(True),
        )
        .first()
    )
    if config is None:
        raise HTTPException(
            status_code=404, detail="No enabled telematics provider configured"
        )
    result = tracking.sync_company_telematics(db, config)
    return TelematicsSyncResult(**result)
