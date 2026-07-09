# app/routers/compliance.py
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.compliance import (
    DRIVER_DOC_TYPES,
    TRUCK_DOC_TYPES,
    ComplianceDocType,
    ComplianceDocument,
)
from app.models.driver import Driver
from app.models.truck import Truck
from app.models.user import User
from app.schemas.common import Page
from app.schemas.compliance import (
    ComplianceDocumentCreate,
    ComplianceDocumentResponse,
    ComplianceDocumentUpdate,
    ExpiringDocument,
)
from app.services.crud import paginate

router = APIRouter(prefix="/compliance", tags=["Compliance"])


def _get_doc_or_404(document_id: int, db: Session, user: User) -> ComplianceDocument:
    document = (
        db.query(ComplianceDocument)
        .filter(
            ComplianceDocument.id == document_id,
            ComplianceDocument.company_id == user.company_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.post("/documents", response_model=ComplianceDocumentResponse, status_code=201)
def create_document(
    payload: ComplianceDocumentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    if payload.truck_id is not None:
        if payload.type not in TRUCK_DOC_TYPES:
            raise HTTPException(
                status_code=422,
                detail=f"'{payload.type.value}' is a driver document type",
            )
        owner = (
            db.query(Truck)
            .filter(
                Truck.id == payload.truck_id,
                Truck.company_id == current_user.company_id,
                Truck.deleted_at.is_(None),
            )
            .first()
        )
        if not owner:
            raise HTTPException(status_code=404, detail="Truck not found")
    else:
        if payload.type not in DRIVER_DOC_TYPES:
            raise HTTPException(
                status_code=422,
                detail=f"'{payload.type.value}' is a truck document type",
            )
        owner = (
            db.query(Driver)
            .filter(
                Driver.id == payload.driver_id,
                Driver.company_id == current_user.company_id,
                Driver.deleted_at.is_(None),
            )
            .first()
        )
        if not owner:
            raise HTTPException(status_code=404, detail="Driver not found")

    document = ComplianceDocument(
        **payload.model_dump(), company_id=current_user.company_id
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


@router.get("/documents", response_model=Page[ComplianceDocumentResponse])
def list_documents(
    truck_id: int | None = None,
    driver_id: int | None = None,
    type: ComplianceDocType | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(ComplianceDocument)
        .filter(ComplianceDocument.company_id == current_user.company_id)
        .order_by(ComplianceDocument.expires_at)
    )
    if truck_id is not None:
        query = query.filter(ComplianceDocument.truck_id == truck_id)
    if driver_id is not None:
        query = query.filter(ComplianceDocument.driver_id == driver_id)
    if type is not None:
        query = query.filter(ComplianceDocument.type == type)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.patch("/documents/{document_id}", response_model=ComplianceDocumentResponse)
def update_document(
    document_id: int,
    payload: ComplianceDocumentUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    document = _get_doc_or_404(document_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(document, field, value)
    db.commit()
    db.refresh(document)
    return document


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    document = _get_doc_or_404(document_id, db, current_user)
    db.delete(document)
    db.commit()


@router.get("/expiring", response_model=list[ExpiringDocument])
def expiring_documents(
    days: int = Query(30, ge=0, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Documents expiring within the window (or already expired), soonest first.
    A document superseded by a newer one of the same type and owner is hidden."""
    today = datetime.now(UTC).date()
    cutoff = today + timedelta(days=days)

    # the newest expiry per (owner, type) is the only one that counts
    newest = (
        db.query(
            ComplianceDocument.truck_id,
            ComplianceDocument.driver_id,
            ComplianceDocument.type,
            func.max(ComplianceDocument.expires_at).label("max_expires"),
        )
        .filter(ComplianceDocument.company_id == current_user.company_id)
        .group_by(
            ComplianceDocument.truck_id,
            ComplianceDocument.driver_id,
            ComplianceDocument.type,
        )
        .subquery()
    )
    documents = (
        db.query(ComplianceDocument)
        .join(
            newest,
            (ComplianceDocument.type == newest.c.type)
            & (ComplianceDocument.expires_at == newest.c.max_expires)
            & (
                func.coalesce(ComplianceDocument.truck_id, -1)
                == func.coalesce(newest.c.truck_id, -1)
            )
            & (
                func.coalesce(ComplianceDocument.driver_id, -1)
                == func.coalesce(newest.c.driver_id, -1)
            ),
        )
        .filter(
            ComplianceDocument.company_id == current_user.company_id,
            ComplianceDocument.expires_at <= cutoff,
        )
        .order_by(ComplianceDocument.expires_at)
        .all()
    )

    results = []
    for document in documents:
        if document.truck_id is not None:
            owner_label = f"truck {document.truck.plate_number}"
        else:
            owner_label = f"driver {document.driver.full_name}"
        results.append(
            ExpiringDocument(
                document=ComplianceDocumentResponse.model_validate(document),
                days_until_expiry=(document.expires_at - today).days,
                owner_label=owner_label,
            )
        )
    return results
