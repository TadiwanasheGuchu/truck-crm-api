# app/routers/inspection.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.driver import Driver
from app.models.inspection import InspectionReport
from app.models.maintenance import MaintenanceRecord, MaintenanceStatus, MaintenanceType
from app.models.truck import Truck, TruckStatus
from app.models.user import User, UserRole
from app.schemas.common import Page
from app.schemas.inspection import InspectionReportCreate, InspectionReportResponse
from app.services.crud import paginate

router = APIRouter(prefix="/inspections", tags=["Inspections"])


@router.post("/", response_model=InspectionReportResponse, status_code=201)
def create_inspection(
    payload: InspectionReportCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """File a DVIR. Drivers may only sign inspections as themselves."""
    if current_user.role == UserRole.driver and payload.driver_id != current_user.driver_id:
        raise HTTPException(
            status_code=403, detail="Drivers can only file their own inspections"
        )
    truck = (
        db.query(Truck)
        .filter(
            Truck.id == payload.truck_id,
            Truck.company_id == current_user.company_id,
            Truck.deleted_at.is_(None),
        )
        .first()
    )
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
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

    data = payload.model_dump()
    create_maintenance = data.pop("create_maintenance_record")
    report = InspectionReport(**data, company_id=current_user.company_id)
    db.add(report)

    if payload.defects_found and create_maintenance:
        db.add(
            MaintenanceRecord(
                company_id=current_user.company_id,
                truck_id=truck.id,
                type=MaintenanceType.repair,
                status=MaintenanceStatus.open,
                description=f"DVIR defect: {payload.defects_description}",
            )
        )
    if not payload.safe_to_operate:
        # unsafe truck is pulled from service; blocks assignment (Phase 4 rules)
        truck.status = TruckStatus.maintenance

    db.commit()
    db.refresh(report)
    return report


@router.get("/", response_model=Page[InspectionReportResponse])
def list_inspections(
    truck_id: int | None = None,
    driver_id: int | None = None,
    defects_only: bool = False,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(InspectionReport)
        .filter(InspectionReport.company_id == current_user.company_id)
        .order_by(InspectionReport.signed_at.desc())
    )
    if current_user.role == UserRole.driver:
        query = query.filter(InspectionReport.driver_id == current_user.driver_id)
    if truck_id is not None:
        query = query.filter(InspectionReport.truck_id == truck_id)
    if driver_id is not None:
        query = query.filter(InspectionReport.driver_id == driver_id)
    if defects_only:
        query = query.filter(InspectionReport.defects_found.is_(True))
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
