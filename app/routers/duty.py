# app/routers/duty.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.driver import Driver
from app.models.duty import DutyLog
from app.models.user import User, UserRole
from app.schemas.common import Page
from app.schemas.duty import DutyLogCreate, DutyLogResponse
from app.services.crud import paginate

router = APIRouter(prefix="/duty-logs", tags=["Hours of Service"])


@router.post("/", response_model=DutyLogResponse, status_code=201)
def create_duty_log(
    payload: DutyLogCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Manual HOS entry. Drivers can only log their own hours."""
    if current_user.role == UserRole.driver and payload.driver_id != current_user.driver_id:
        raise HTTPException(status_code=403, detail="Drivers can only log their own hours")
    driver = (
        db.query(Driver)
        .filter(
            Driver.id == payload.driver_id,
            Driver.company_id == current_user.company_id,
            Driver.deleted_at.is_(None),
        )
        .first()
    )
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    log = DutyLog(**payload.model_dump(), company_id=current_user.company_id)
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


@router.get("/", response_model=Page[DutyLogResponse])
def list_duty_logs(
    driver_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(DutyLog)
        .filter(DutyLog.company_id == current_user.company_id)
        .order_by(DutyLog.started_at.desc())
    )
    if current_user.role == UserRole.driver:
        query = query.filter(DutyLog.driver_id == current_user.driver_id)
    elif driver_id is not None:
        query = query.filter(DutyLog.driver_id == driver_id)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
