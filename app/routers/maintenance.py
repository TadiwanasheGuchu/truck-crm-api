# app/routers/maintenance.py
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.maintenance import (
    MaintenanceRecord,
    MaintenanceSchedule,
    MaintenanceStatus,
)
from app.models.truck import Truck
from app.models.user import User
from app.schemas.common import Page
from app.schemas.maintenance import (
    MaintenanceDueItem,
    MaintenanceRecordCreate,
    MaintenanceRecordResponse,
    MaintenanceRecordUpdate,
    MaintenanceScheduleCreate,
    MaintenanceScheduleResponse,
    MaintenanceScheduleUpdate,
)
from app.services.crud import paginate
from app.services.fleet import schedules_due

router = APIRouter(prefix="/maintenance", tags=["Maintenance"])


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


def _advance_odometer(truck: Truck, odometer_km: float | None) -> None:
    if odometer_km is None:
        return
    if truck.current_odometer_km is not None and odometer_km < truck.current_odometer_km:
        raise HTTPException(
            status_code=409,
            detail=f"Odometer cannot go backwards (current: {truck.current_odometer_km} km)",
        )
    truck.current_odometer_km = odometer_km


# ---------- records ----------


@router.post("/records", response_model=MaintenanceRecordResponse, status_code=201)
def create_record(
    payload: MaintenanceRecordCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = _get_truck_or_404(payload.truck_id, db, current_user)
    data = payload.model_dump()
    schedule_id = data.pop("schedule_id")
    _advance_odometer(truck, data["odometer_km"])
    if data["performed_at"] is not None:
        truck.last_service_date = data["performed_at"].date()

    record = MaintenanceRecord(**data, company_id=current_user.company_id)
    db.add(record)

    if schedule_id is not None:
        schedule = (
            db.query(MaintenanceSchedule)
            .filter(
                MaintenanceSchedule.id == schedule_id,
                MaintenanceSchedule.company_id == current_user.company_id,
                MaintenanceSchedule.truck_id == truck.id,
            )
            .first()
        )
        if not schedule:
            raise HTTPException(
                status_code=404, detail="Schedule not found for this truck"
            )
        base_odometer = data["odometer_km"] or truck.current_odometer_km
        if schedule.interval_km is not None and base_odometer is not None:
            schedule.next_due_odometer_km = base_odometer + schedule.interval_km
        if schedule.interval_days is not None:
            base_date = (
                data["performed_at"].date()
                if data["performed_at"]
                else datetime.now(UTC).date()
            )
            schedule.next_due_date = base_date + timedelta(days=schedule.interval_days)

    db.commit()
    db.refresh(record)
    return record


@router.get("/records", response_model=Page[MaintenanceRecordResponse])
def list_records(
    truck_id: int | None = None,
    status: MaintenanceStatus | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(MaintenanceRecord)
        .filter(MaintenanceRecord.company_id == current_user.company_id)
        .order_by(MaintenanceRecord.created_at.desc())
    )
    if truck_id is not None:
        query = query.filter(MaintenanceRecord.truck_id == truck_id)
    if status is not None:
        query = query.filter(MaintenanceRecord.status == status)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.patch("/records/{record_id}", response_model=MaintenanceRecordResponse)
def update_record(
    record_id: int,
    payload: MaintenanceRecordUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    record = (
        db.query(MaintenanceRecord)
        .filter(
            MaintenanceRecord.id == record_id,
            MaintenanceRecord.company_id == current_user.company_id,
        )
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Maintenance record not found")
    data = payload.model_dump(exclude_unset=True)
    if "odometer_km" in data:
        _advance_odometer(record.truck, data["odometer_km"])
    for field, value in data.items():
        setattr(record, field, value)
    db.commit()
    db.refresh(record)
    return record


# ---------- schedules ----------


@router.post("/schedules", response_model=MaintenanceScheduleResponse, status_code=201)
def create_schedule(
    payload: MaintenanceScheduleCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = _get_truck_or_404(payload.truck_id, db, current_user)
    data = payload.model_dump()
    # default the first due point from the truck's current position in time/km
    if data["next_due_odometer_km"] is None and data["interval_km"] is not None:
        if truck.current_odometer_km is not None:
            data["next_due_odometer_km"] = truck.current_odometer_km + data["interval_km"]
    if data["next_due_date"] is None and data["interval_days"] is not None:
        data["next_due_date"] = datetime.now(UTC).date() + timedelta(
            days=data["interval_days"]
        )
    schedule = MaintenanceSchedule(**data, company_id=current_user.company_id)
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return schedule


@router.get("/schedules", response_model=Page[MaintenanceScheduleResponse])
def list_schedules(
    truck_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(MaintenanceSchedule)
        .filter(MaintenanceSchedule.company_id == current_user.company_id)
        .order_by(MaintenanceSchedule.id)
    )
    if truck_id is not None:
        query = query.filter(MaintenanceSchedule.truck_id == truck_id)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.patch("/schedules/{schedule_id}", response_model=MaintenanceScheduleResponse)
def update_schedule(
    schedule_id: int,
    payload: MaintenanceScheduleUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    schedule = (
        db.query(MaintenanceSchedule)
        .filter(
            MaintenanceSchedule.id == schedule_id,
            MaintenanceSchedule.company_id == current_user.company_id,
        )
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(schedule, field, value)
    db.commit()
    db.refresh(schedule)
    return schedule


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    schedule = (
        db.query(MaintenanceSchedule)
        .filter(
            MaintenanceSchedule.id == schedule_id,
            MaintenanceSchedule.company_id == current_user.company_id,
        )
        .first()
    )
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    db.delete(schedule)
    db.commit()


# ---------- due ----------


@router.get("/due", response_model=list[MaintenanceDueItem])
def maintenance_due(
    within_days: int = Query(0, ge=0, le=365),
    within_km: float = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Schedules due or overdue by date or odometer, with optional look-ahead."""
    due = schedules_due(db, current_user.company_id, within_days, within_km)
    return [
        MaintenanceDueItem(
            schedule=MaintenanceScheduleResponse.model_validate(schedule),
            truck_plate=schedule.truck.plate_number,
            truck_odometer_km=schedule.truck.current_odometer_km,
            due_reason=reason,
        )
        for schedule, reason in due
    ]
