# app/routers/driver_app.py
"""Mobile-first API surface for drivers. Thin wrappers over existing logic:
the same transition, POD, expense, and settlement rules apply."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.client import Client
from app.models.duty import DutyLog, DutyStatus
from app.models.finance import Expense, Settlement
from app.models.portal import DeviceToken
from app.models.trip import TripEventType
from app.models.user import User
from app.routers.document import attach_document
from app.routers.inspection import create_inspection
from app.routers.trip import _get_segment_or_404, change_segment_status
from app.schemas.duty import DutyLogResponse
from app.schemas.file import TripDocumentCreate, TripDocumentResponse
from app.schemas.finance import ExpenseResponse, SettlementResponse
from app.schemas.inspection import InspectionReportCreate, InspectionReportResponse
from app.schemas.mobile import (
    DeviceTokenCreate,
    DriverExpenseCreate,
    DriverPodRequest,
    DriverSegmentStatusUpdate,
    DriverTripItem,
    DutyStatusResponse,
    DutySwitchRequest,
)
from app.schemas.trip import SegmentStatusUpdate, TripSegmentResponse
from app.services.dispatch import log_event, upcoming_segments

router = APIRouter(prefix="/driver", tags=["Driver app"])


def _me(current_user: User) -> int:
    if current_user.driver_id is None:
        raise HTTPException(
            status_code=409, detail="Your account is not linked to a driver record"
        )
    return current_user.driver_id


@router.get("/trips", response_model=list[DriverTripItem])
def my_trips(
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """My active and upcoming segments with everything a driver needs on the road."""
    driver_id = _me(current_user)
    segments = upcoming_segments(db, current_user.company_id, driver_id=driver_id)
    client_ids = {s.trip.client_id for s in segments}
    clients = {
        c.id: c
        for c in db.query(Client).filter(Client.id.in_(client_ids)).all()
    } if client_ids else {}
    items = []
    for segment in segments:
        trip = segment.trip
        client = clients.get(trip.client_id)
        items.append(
            DriverTripItem(
                segment_id=segment.id,
                trip_id=trip.id,
                trip_reference=trip.reference_number,
                status=segment.status,
                origin=segment.origin,
                destination=segment.destination,
                distance_km=segment.distance_km,
                pickup_window_start=segment.pickup_window_start,
                pickup_window_end=segment.pickup_window_end,
                delivery_window_start=segment.delivery_window_start,
                delivery_window_end=segment.delivery_window_end,
                cargo_description=trip.cargo_description,
                special_instructions=trip.special_instructions,
                client_name=client.company_name if client else None,
                client_phone=client.phone if client else None,
            )
        )
    return items


@router.post("/segments/{segment_id}/status", response_model=TripSegmentResponse)
def update_my_segment_status(
    segment_id: int,
    payload: DriverSegmentStatusUpdate,
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """Advance my segment through the lifecycle, with an optional GPS stamp."""
    segment = change_segment_status(
        segment_id, SegmentStatusUpdate(status=payload.status), current_user, db
    )
    if payload.lat is not None and payload.lng is not None:
        log_event(
            db,
            segment.trip_id,
            TripEventType.note,
            current_user.id,
            segment_id=segment.id,
            new_value=f"{payload.lat:.5f},{payload.lng:.5f}",
            note=f"Status set to {payload.status.value} at this location",
        )
        db.commit()
    return segment


@router.post(
    "/segments/{segment_id}/pod", response_model=TripDocumentResponse, status_code=201
)
def upload_my_pod(
    segment_id: int,
    payload: DriverPodRequest,
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """Attach a proof-of-delivery photo (uploaded via POST /files) to my segment."""
    segment = _get_segment_or_404(segment_id, db, current_user)
    if segment.driver_id != current_user.driver_id:
        raise HTTPException(status_code=403, detail="Not your segment")
    document = TripDocumentCreate(
        file_id=payload.file_id,
        type="pod",
        segment_id=segment.id,
        received_by=payload.received_by,
    )
    return attach_document(segment.trip_id, document, current_user, db)


@router.post("/expenses", response_model=ExpenseResponse, status_code=201)
def log_my_expense(
    payload: DriverExpenseCreate,
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """Receipt from the road — always recorded as paid by the driver so it
    lands on the next settlement as a reimbursement."""
    driver_id = _me(current_user)
    expense = Expense(
        **payload.model_dump(),
        driver_id=driver_id,
        paid_by_driver=True,
        company_id=current_user.company_id,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


@router.get("/settlements", response_model=list[SettlementResponse])
def my_settlements(
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    driver_id = _me(current_user)
    return (
        db.query(Settlement)
        .filter(
            Settlement.company_id == current_user.company_id,
            Settlement.driver_id == driver_id,
        )
        .order_by(Settlement.created_at.desc())
        .all()
    )


@router.post("/inspections", response_model=InspectionReportResponse, status_code=201)
def file_my_inspection(
    payload: InspectionReportCreate,
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """DVIR from the phone; same rules as POST /inspections."""
    return create_inspection(payload, current_user, db)


# ---------- duty quick-switch ----------


def _open_log(db: Session, company_id: int, driver_id: int) -> DutyLog | None:
    return (
        db.query(DutyLog)
        .filter(
            DutyLog.company_id == company_id,
            DutyLog.driver_id == driver_id,
            DutyLog.ended_at.is_(None),
        )
        .order_by(DutyLog.started_at.desc())
        .first()
    )


@router.get("/duty-status", response_model=DutyStatusResponse)
def my_duty_status(
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    driver_id = _me(current_user)
    log = _open_log(db, current_user.company_id, driver_id)
    return DutyStatusResponse(
        status=log.status if log else DutyStatus.off_duty,
        since=log.started_at if log else None,
    )


@router.post("/duty-status", response_model=DutyStatusResponse)
def switch_duty_status(
    payload: DutySwitchRequest,
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    """One-tap duty switch: closes the open log and starts a new one."""
    driver_id = _me(current_user)
    now = datetime.now(UTC)
    open_log = _open_log(db, current_user.company_id, driver_id)
    if open_log is not None:
        if open_log.status == payload.status:
            return DutyStatusResponse(status=open_log.status, since=open_log.started_at)
        open_log.ended_at = now
    new_log = DutyLog(
        company_id=current_user.company_id,
        driver_id=driver_id,
        status=payload.status,
        started_at=now,
        ended_at=None,
    )
    db.add(new_log)
    db.commit()
    db.refresh(new_log)
    return DutyStatusResponse(status=new_log.status, since=new_log.started_at)


@router.get("/duty-logs", response_model=list[DutyLogResponse])
def my_duty_logs(
    current_user: User = Depends(require_roles("driver")),
    db: Session = Depends(get_db),
):
    driver_id = _me(current_user)
    return (
        db.query(DutyLog)
        .filter(
            DutyLog.company_id == current_user.company_id,
            DutyLog.driver_id == driver_id,
        )
        .order_by(DutyLog.started_at.desc())
        .limit(50)
        .all()
    )


# ---------- push devices ----------


@router.post("/devices", status_code=201)
def register_device(
    payload: DeviceTokenCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(DeviceToken).filter(DeviceToken.token == payload.token).first()
    )
    if existing:
        existing.user_id = current_user.id
        existing.platform = payload.platform
    else:
        db.add(DeviceToken(**payload.model_dump(), user_id=current_user.id))
    db.commit()
    return {"registered": True}


@router.delete("/devices/{token}", status_code=204)
def unregister_device(
    token: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(DeviceToken).filter(
        DeviceToken.token == token, DeviceToken.user_id == current_user.id
    ).delete()
    db.commit()
