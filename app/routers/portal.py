# app/routers/portal.py
"""Customer portal API (client_user accounts) + login-free tracking links
+ staff-side quote handling."""
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_portal_user, require_roles
from app.core.security import create_tracking_token, decode_tracking_token
from app.models.billing import Invoice, InvoiceStatus
from app.models.client import Client
from app.models.company import Company
from app.models.file import TripDocument, TripDocumentType
from app.models.notification import NotificationEvent
from app.models.portal import QuoteRequest, QuoteStatus
from app.models.trip import Trip, TripEventType, TripSegment, TripStatus
from app.models.user import User
from app.schemas.portal import (
    PortalDocument,
    PortalInvoice,
    QuoteRequestCreate,
    QuoteRequestResponse,
    QuoteUpdate,
    ShareLinkResponse,
    ShipmentSummary,
    TrackingTimeline,
)
from app.services import billing, dispatch, notify, storage
from app.services import portal as portal_service
from app.services.crud import commit_or_conflict

router = APIRouter(prefix="/portal", tags=["Portal"])
public_router = APIRouter(tags=["Portal"])
quotes_router = APIRouter(prefix="/quotes", tags=["Quotes"])


def _client_trip_or_404(trip_id: int, db: Session, user: User) -> Trip:
    trip = (
        db.query(Trip)
        .filter(
            Trip.id == trip_id,
            Trip.company_id == user.company_id,
            Trip.client_id == user.client_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Shipment not found")
    return trip


def _summary(db: Session, trip: Trip) -> ShipmentSummary:
    origin, destination = portal_service.shipment_route(trip)
    position, eta = portal_service.shipment_live_status(db, trip)
    return ShipmentSummary(
        id=trip.id,
        reference_number=trip.reference_number,
        status=trip.overall_status,
        cargo_description=trip.cargo_description,
        origin=origin,
        destination=destination,
        created_at=trip.created_at,
        approx_position=position,
        eta=eta,
    )


def _timeline(db: Session, trip: Trip) -> TrackingTimeline:
    origin, destination = portal_service.shipment_route(trip)
    return TrackingTimeline(
        reference_number=trip.reference_number,
        status=trip.overall_status,
        origin=origin,
        destination=destination,
        events=portal_service.tracking_timeline(db, trip),
    )


@router.get("/shipments", response_model=list[ShipmentSummary])
def list_shipments(
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    trips = (
        db.query(Trip)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.client_id == current_user.client_id,
            Trip.deleted_at.is_(None),
        )
        .order_by(Trip.created_at.desc())
        .limit(100)
        .all()
    )
    return [_summary(db, trip) for trip in trips]


@router.get("/shipments/{trip_id}/tracking", response_model=TrackingTimeline)
def shipment_tracking(
    trip_id: int,
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    trip = _client_trip_or_404(trip_id, db, current_user)
    return _timeline(db, trip)


@router.get("/shipments/{trip_id}/share", response_model=ShareLinkResponse)
def share_shipment(
    trip_id: int,
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    """Signed tracking link that works without a login."""
    trip = _client_trip_or_404(trip_id, db, current_user)
    lifetime = timedelta(days=settings.TRACKING_LINK_EXPIRY_DAYS)
    token = create_tracking_token(trip.id, lifetime)
    return ShareLinkResponse(
        token=token,
        url_path=f"/api/v1/track/{token}",
        expires_at=datetime.now(UTC) + lifetime,
    )


@public_router.get("/track/{token}", response_model=TrackingTimeline)
def public_tracking(token: str, db: Session = Depends(get_db)):
    """Login-free shipment tracking. The token names exactly one trip and
    expires on its own; nothing beyond the sanitized timeline is exposed."""
    try:
        trip_id = decode_tracking_token(token)
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=410, detail="Tracking link is invalid or has expired"
        ) from None
    trip = (
        db.query(Trip)
        .filter(Trip.id == trip_id, Trip.deleted_at.is_(None))
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Shipment not found")
    # links die N days after delivery even if the token itself is younger
    if trip.overall_status == TripStatus.completed:
        delivered_at = trip.updated_at
        if delivered_at.tzinfo is None:
            delivered_at = delivered_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - delivered_at > timedelta(
            days=settings.TRACKING_LINK_EXPIRY_DAYS
        ):
            raise HTTPException(
                status_code=410, detail="Tracking link is invalid or has expired"
            )
    return _timeline(db, trip)


@router.get("/invoices", response_model=list[PortalInvoice])
def portal_invoices(
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    invoices = (
        db.query(Invoice)
        .filter(
            Invoice.company_id == current_user.company_id,
            Invoice.client_id == current_user.client_id,
            Invoice.status.notin_([InvoiceStatus.draft, InvoiceStatus.void]),
        )
        .order_by(Invoice.created_at.desc())
        .all()
    )
    return [
        PortalInvoice(
            id=inv.id,
            invoice_number=inv.invoice_number,
            status=inv.status,
            total=inv.total,
            balance=billing.invoice_balance(inv),
            currency=inv.currency,
            issued_at=inv.issued_at,
            due_at=inv.due_at,
        )
        for inv in invoices
    ]


@router.get("/invoices/{invoice_id}/pdf")
def portal_invoice_pdf(
    invoice_id: int,
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    from app.services import pdf as pdf_service

    invoice = (
        db.query(Invoice)
        .filter(
            Invoice.id == invoice_id,
            Invoice.company_id == current_user.company_id,
            Invoice.client_id == current_user.client_id,
            Invoice.status.notin_([InvoiceStatus.draft, InvoiceStatus.void]),
        )
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    company = db.query(Company).filter(Company.id == current_user.company_id).first()
    client = db.query(Client).filter(Client.id == invoice.client_id).first()
    payload = pdf_service.invoice_pdf(invoice, company, client)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{invoice.invoice_number}.pdf"'
        },
    )


@router.get("/documents", response_model=list[PortalDocument])
def portal_documents(
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    """The client's PODs and BOLs across their shipments."""
    rows = (
        db.query(TripDocument, Trip.reference_number)
        .join(Trip, TripDocument.trip_id == Trip.id)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.client_id == current_user.client_id,
            Trip.deleted_at.is_(None),
            TripDocument.type.in_([TripDocumentType.pod, TripDocumentType.bol]),
        )
        .order_by(TripDocument.id.desc())
        .all()
    )
    return [
        PortalDocument(
            id=doc.id,
            trip_id=doc.trip_id,
            trip_reference=reference,
            type=doc.type,
            received_by=doc.received_by,
            created_at=doc.created_at,
            file_id=doc.file_id,
        )
        for doc, reference in rows
    ]


@router.get("/documents/{document_id}/file")
def portal_document_file(
    document_id: int,
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(TripDocument)
        .join(Trip, TripDocument.trip_id == Trip.id)
        .filter(
            TripDocument.id == document_id,
            Trip.company_id == current_user.company_id,
            Trip.client_id == current_user.client_id,
            TripDocument.type.in_([TripDocumentType.pod, TripDocumentType.bol]),
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    payload = storage.get_storage().read(row.file.storage_key)
    return Response(
        content=payload,
        media_type=row.file.content_type,
        headers={"Content-Disposition": f'inline; filename="{row.file.filename}"'},
    )


# ---------- quote requests ----------


@router.post("/quote-requests", response_model=QuoteRequestResponse, status_code=201)
def create_quote_request(
    payload: QuoteRequestCreate,
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    quote = QuoteRequest(
        **payload.model_dump(),
        company_id=current_user.company_id,
        client_id=current_user.client_id,
        created_by=current_user.id,
    )
    db.add(quote)
    db.commit()
    db.refresh(quote)
    return quote


@router.get("/quote-requests", response_model=list[QuoteRequestResponse])
def list_my_quote_requests(
    current_user: User = Depends(get_portal_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(QuoteRequest)
        .filter(
            QuoteRequest.company_id == current_user.company_id,
            QuoteRequest.client_id == current_user.client_id,
        )
        .order_by(QuoteRequest.created_at.desc())
        .all()
    )


# ---------- staff side of quotes ----------


@quotes_router.get("/", response_model=list[QuoteRequestResponse])
def list_quotes(
    status: QuoteStatus | None = None,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    query = (
        db.query(QuoteRequest)
        .filter(QuoteRequest.company_id == current_user.company_id)
        .order_by(QuoteRequest.created_at.desc())
    )
    if status is not None:
        query = query.filter(QuoteRequest.status == status)
    return query.all()


def _get_quote_or_404(quote_id: int, db: Session, user: User) -> QuoteRequest:
    quote = (
        db.query(QuoteRequest)
        .filter(
            QuoteRequest.id == quote_id,
            QuoteRequest.company_id == user.company_id,
        )
        .first()
    )
    if not quote:
        raise HTTPException(status_code=404, detail="Quote request not found")
    return quote


@quotes_router.patch("/{quote_id}", response_model=QuoteRequestResponse)
def update_quote(
    quote_id: int,
    payload: QuoteUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    quote = _get_quote_or_404(quote_id, db, current_user)
    if quote.status == QuoteStatus.converted:
        raise HTTPException(status_code=409, detail="Quote is already converted")
    data = payload.model_dump(exclude_unset=True)
    if data.get("status") == QuoteStatus.converted:
        raise HTTPException(
            status_code=409, detail="Use POST /quotes/{id}/convert to convert"
        )
    for field, value in data.items():
        setattr(quote, field, value)
    notify.notify_users(
        db,
        current_user.company_id,
        notify.client_users(db, current_user.company_id, quote.client_id),
        NotificationEvent.quote_updated,
        title=f"Quote #{quote.id} {quote.status.value}",
        body=(
            f"Your quote request {quote.origin} -> {quote.destination} is now "
            f"{quote.status.value}"
            + (f" at {quote.quoted_amount}" if quote.quoted_amount else "")
            + "."
        ),
        entity_type="quote_request",
        entity_id=quote.id,
    )
    db.commit()
    db.refresh(quote)
    return quote


@quotes_router.post("/{quote_id}/convert", response_model=QuoteRequestResponse)
def convert_quote(
    quote_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Turn an accepted quote into a pre-filled trip with one pending segment."""
    quote = _get_quote_or_404(quote_id, db, current_user)
    if quote.status == QuoteStatus.converted:
        raise HTTPException(status_code=409, detail="Quote is already converted")

    trip = Trip(
        company_id=current_user.company_id,
        client_id=quote.client_id,
        reference_number=dispatch.next_reference_number(db, current_user.company_id),
        cargo_description=quote.cargo_description,
        cargo_weight_kg=quote.cargo_weight_kg,
        rate_amount=quote.quoted_amount,
        special_instructions=quote.notes,
    )
    db.add(trip)
    db.flush()
    db.add(
        TripSegment(
            trip_id=trip.id,
            origin=quote.origin,
            destination=quote.destination,
            sequence_order=1,
        )
    )
    dispatch.log_event(
        db,
        trip.id,
        TripEventType.created,
        current_user.id,
        note=f"converted from quote request #{quote.id}",
    )
    quote.status = QuoteStatus.converted
    quote.trip_id = trip.id
    notify.notify_users(
        db,
        current_user.company_id,
        notify.client_users(db, current_user.company_id, quote.client_id),
        NotificationEvent.shipment_booked,
        title=f"Shipment {trip.reference_number} booked",
        body=(
            f"Your quote request {quote.origin} -> {quote.destination} was booked "
            f"as shipment {trip.reference_number}."
        ),
        entity_type="trip",
        entity_id=trip.id,
    )
    commit_or_conflict(db, "Could not allocate a unique trip reference; please retry")
    db.refresh(quote)
    return quote
