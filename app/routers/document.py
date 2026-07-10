# app/routers/document.py
"""Trip document attachments (BOL / POD / rate confirmations)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.file import TripDocument, TripDocumentType
from app.models.trip import Trip, TripEventType, TripSegment
from app.models.user import User, UserRole
from app.routers.file import get_file_or_404
from app.schemas.file import TripDocumentCreate, TripDocumentResponse
from app.services.dispatch import log_event

router = APIRouter(tags=["Trip documents"])


def _get_trip_or_404(trip_id: int, db: Session, user: User) -> Trip:
    trip = (
        db.query(Trip)
        .filter(
            Trip.id == trip_id,
            Trip.company_id == user.company_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


@router.post(
    "/trips/{trip_id}/documents", response_model=TripDocumentResponse, status_code=201
)
def attach_document(
    trip_id: int,
    payload: TripDocumentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Attach an uploaded file to a trip. Drivers may only attach documents to
    trips they are driving (the POD flow)."""
    trip = _get_trip_or_404(trip_id, db, current_user)
    get_file_or_404(payload.file_id, db, current_user)

    if payload.segment_id is not None:
        segment = (
            db.query(TripSegment)
            .filter(TripSegment.id == payload.segment_id, TripSegment.trip_id == trip.id)
            .first()
        )
        if not segment:
            raise HTTPException(status_code=404, detail="Segment not found on this trip")

    if current_user.role == UserRole.driver:
        on_trip = any(
            s.driver_id == current_user.driver_id for s in trip.segments
        )
        if not on_trip:
            raise HTTPException(
                status_code=403, detail="You are not assigned to this trip"
            )

    if payload.type == TripDocumentType.pod and not payload.received_by:
        raise HTTPException(
            status_code=422, detail="received_by is required for a POD"
        )

    document = TripDocument(
        **payload.model_dump(),
        trip_id=trip.id,
        company_id=current_user.company_id,
        uploaded_by=current_user.id,
    )
    db.add(document)
    db.flush()
    log_event(
        db,
        trip.id,
        TripEventType.document_added,
        current_user.id,
        segment_id=payload.segment_id,
        new_value=payload.type.value,
    )
    db.commit()
    db.refresh(document)
    return document


@router.get("/trips/{trip_id}/documents", response_model=list[TripDocumentResponse])
def list_documents(
    trip_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    return (
        db.query(TripDocument)
        .filter(TripDocument.trip_id == trip.id)
        .order_by(TripDocument.id)
        .all()
    )
