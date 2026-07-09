# app/routers/driver.py
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.company import Company
from app.models.driver import Driver, DriverStatus
from app.models.trip import Trip, TripSegment, TripStatus
from app.models.user import User, UserRole
from app.schemas.common import Page
from app.schemas.dispatch import ScheduleItem
from app.schemas.driver import DriverCreate, DriverResponse, DriverUpdate
from app.schemas.duty import DriverHoursSummary
from app.services.crud import apply_sort, commit_or_conflict, paginate
from app.services.dispatch import upcoming_segments
from app.services.fleet import duty_hours_summary, hos_warnings

router = APIRouter(prefix="/drivers", tags=["Drivers"])

SORT_MAP = {
    "created_at": Driver.created_at,
    "updated_at": Driver.updated_at,
    "full_name": Driver.full_name,
}

DUPLICATE_MSG = "A driver with this license number already exists in your company"


def _scoped(db: Session, user: User):
    return db.query(Driver).filter(
        Driver.company_id == user.company_id, Driver.deleted_at.is_(None)
    )


def _get_or_404(driver_id: int, db: Session, user: User) -> Driver:
    driver = _scoped(db, user).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    return driver


@router.get("/", response_model=Page[DriverResponse])
def list_drivers(
    status: DriverStatus | None = None,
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
        query = query.filter(Driver.status == status)
    if q:
        pattern = f"%{q}%"
        query = query.filter(
            or_(Driver.full_name.ilike(pattern), Driver.license_number.ilike(pattern))
        )
    query = apply_sort(query, SORT_MAP, sort, order)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/", response_model=DriverResponse, status_code=201)
def create_driver(
    payload: DriverCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    driver = Driver(**payload.model_dump(), company_id=current_user.company_id)
    db.add(driver)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(driver)
    return driver


@router.get("/{driver_id}", response_model=DriverResponse)
def get_driver(
    driver_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_404(driver_id, db, current_user)


@router.get("/{driver_id}/schedule", response_model=list[ScheduleItem])
def driver_schedule(
    driver_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    driver = _get_or_404(driver_id, db, current_user)
    if current_user.role == UserRole.driver and current_user.driver_id != driver.id:
        raise HTTPException(
            status_code=403, detail="Drivers can only view their own schedule"
        )
    segments = upcoming_segments(db, current_user.company_id, driver_id=driver.id)
    return [ScheduleItem.from_segment(s) for s in segments]


@router.get("/{driver_id}/hours", response_model=DriverHoursSummary)
def driver_hours(
    driver_id: int,
    period: Literal["day", "week", "month"] = "week",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    driver = _get_or_404(driver_id, db, current_user)
    if current_user.role == UserRole.driver and current_user.driver_id != driver.id:
        raise HTTPException(
            status_code=403, detail="Drivers can only view their own hours"
        )
    company = db.query(Company).filter(Company.id == current_user.company_id).first()
    return DriverHoursSummary(
        driver_id=driver.id,
        period=period,
        hours=duty_hours_summary(db, current_user.company_id, driver.id, period),
        daily_driving_limit_hours=company.hos_daily_driving_limit_hours,
        weekly_driving_limit_hours=company.hos_weekly_driving_limit_hours,
        warnings=hos_warnings(db, company, driver.id),
    )


@router.patch("/{driver_id}", response_model=DriverResponse)
def update_driver(
    driver_id: int,
    payload: DriverUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    driver = _get_or_404(driver_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(driver, field, value)
    commit_or_conflict(db, DUPLICATE_MSG)
    db.refresh(driver)
    return driver


@router.delete("/{driver_id}", status_code=204)
def delete_driver(
    driver_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    driver = _get_or_404(driver_id, db, current_user)
    active_ref = (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            TripSegment.driver_id == driver.id,
            Trip.deleted_at.is_(None),
            Trip.overall_status.in_([TripStatus.planned, TripStatus.in_progress]),
        )
        .first()
    )
    if active_ref:
        raise HTTPException(
            status_code=409,
            detail=f"Driver is assigned to active trip {active_ref.trip_id} "
            "and cannot be deleted",
        )
    driver.deleted_at = func.now()
    db.commit()
