# app/routers/incident.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.incident import Incident, IncidentSeverity, IncidentType
from app.models.truck import Truck
from app.models.user import User
from app.schemas.common import Page
from app.schemas.incident import IncidentCreate, IncidentResponse, IncidentUpdate
from app.services.crud import paginate

router = APIRouter(prefix="/incidents", tags=["Incidents"])


def _get_or_404(incident_id: int, db: Session, user: User) -> Incident:
    incident = (
        db.query(Incident)
        .filter(Incident.id == incident_id, Incident.company_id == user.company_id)
        .first()
    )
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@router.post("/", response_model=IncidentResponse, status_code=201)
def create_incident(
    payload: IncidentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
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
    incident = Incident(**payload.model_dump(), company_id=current_user.company_id)
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


@router.get("/", response_model=Page[IncidentResponse])
def list_incidents(
    truck_id: int | None = None,
    driver_id: int | None = None,
    type: IncidentType | None = None,
    severity: IncidentSeverity | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Incident)
        .filter(Incident.company_id == current_user.company_id)
        .order_by(Incident.occurred_at.desc())
    )
    if truck_id is not None:
        query = query.filter(Incident.truck_id == truck_id)
    if driver_id is not None:
        query = query.filter(Incident.driver_id == driver_id)
    if type is not None:
        query = query.filter(Incident.type == type)
    if severity is not None:
        query = query.filter(Incident.severity == severity)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_404(incident_id, db, current_user)


@router.patch("/{incident_id}", response_model=IncidentResponse)
def update_incident(
    incident_id: int,
    payload: IncidentUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    incident = _get_or_404(incident_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(incident, field, value)
    db.commit()
    db.refresh(incident)
    return incident


@router.delete("/{incident_id}", status_code=204)
def delete_incident(
    incident_id: int,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    incident = _get_or_404(incident_id, db, current_user)
    db.delete(incident)
    db.commit()
