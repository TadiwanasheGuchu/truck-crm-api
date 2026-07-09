# app/routers/truck.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.truck import Truck
from app.models.user import User
from app.schemas.truck import TruckCreate, TruckResponse

router = APIRouter(prefix="/trucks", tags=["Trucks"])


@router.post("/", response_model=TruckResponse, status_code=201)
def create_truck(
    payload: TruckCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = Truck(**payload.model_dump(), company_id=current_user.company_id)
    db.add(truck)
    db.commit()
    db.refresh(truck)
    return truck


@router.get("/{truck_id}", response_model=TruckResponse)
def get_truck(
    truck_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    truck = (
        db.query(Truck)
        .filter(Truck.id == truck_id, Truck.company_id == current_user.company_id)
        .first()
    )
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    return truck
