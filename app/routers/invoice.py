# app/routers/invoice.py
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.billing import (
    AccessorialCharge,
    Invoice,
    InvoiceLineItem,
    InvoiceStatus,
    Payment,
)
from app.models.client import Client
from app.models.company import Company
from app.models.file import TripDocument, TripDocumentType
from app.models.notification import NotificationEvent
from app.models.trip import Trip, TripStatus
from app.models.user import User
from app.schemas.billing import (
    AgingBucket,
    AgingReport,
    InvoiceFromTripsRequest,
    InvoiceResponse,
    PaymentCreate,
)
from app.schemas.common import Page
from app.services import billing, notify, pdf
from app.services.crud import commit_or_conflict, paginate

router = APIRouter(prefix="/invoices", tags=["Invoices"])

NUMBER_CONFLICT_MSG = "Could not allocate a unique invoice number; please retry"


def _get_or_404(invoice_id: int, db: Session, user: User) -> Invoice:
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id, Invoice.company_id == user.company_id)
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


def _refresh_company_statuses(db: Session, company_id: int) -> None:
    """Overdue is computed on read until scheduled jobs arrive in Phase 7."""
    candidates = (
        db.query(Invoice)
        .filter(
            Invoice.company_id == company_id,
            Invoice.status.in_(
                [InvoiceStatus.sent, InvoiceStatus.partially_paid, InvoiceStatus.overdue]
            ),
        )
        .all()
    )
    for invoice in candidates:
        billing.refresh_invoice_status(invoice)
    db.commit()


@router.post("/from-trips", response_model=InvoiceResponse, status_code=201)
def create_invoice_from_trips(
    payload: InvoiceFromTripsRequest,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Build a draft invoice from completed, not-yet-invoiced trips of one client."""
    trips = (
        db.query(Trip)
        .filter(
            Trip.id.in_(payload.trip_ids),
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
        )
        .all()
    )
    if len(trips) != len(set(payload.trip_ids)):
        raise HTTPException(status_code=404, detail="One or more trips not found")

    client_ids = {t.client_id for t in trips}
    if len(client_ids) > 1:
        raise HTTPException(
            status_code=409, detail="All trips must belong to the same client"
        )
    not_completed = [t.reference_number for t in trips if t.overall_status != TripStatus.completed]
    if not_completed:
        raise HTTPException(
            status_code=409,
            detail=f"Only completed trips can be invoiced: {', '.join(not_completed)}",
        )
    already = [t.reference_number for t in trips if t.invoice_id is not None]
    if already:
        raise HTTPException(
            status_code=409,
            detail=f"Trips already invoiced: {', '.join(already)}",
        )

    company = db.query(Company).filter(Company.id == current_user.company_id).first()
    if company.require_pod_for_invoicing:
        trips_with_pod = {
            row[0]
            for row in db.query(TripDocument.trip_id)
            .filter(
                TripDocument.trip_id.in_([t.id for t in trips]),
                TripDocument.type == TripDocumentType.pod,
            )
            .distinct()
            .all()
        }
        missing = [t.reference_number for t in trips if t.id not in trips_with_pod]
        if missing:
            raise HTTPException(
                status_code=409,
                detail=f"POD required before invoicing: {', '.join(missing)}",
            )

    invoice = Invoice(
        company_id=current_user.company_id,
        client_id=client_ids.pop(),
        invoice_number=billing.next_invoice_number(db, current_user.company_id),
        currency=trips[0].currency,
        notes=payload.notes,
    )
    db.add(invoice)
    db.flush()

    subtotal = Decimal("0")
    for trip in trips:
        base = billing.trip_base_revenue(trip)
        if base > 0:
            db.add(
                InvoiceLineItem(
                    invoice_id=invoice.id,
                    trip_id=trip.id,
                    description=f"{trip.reference_number} freight ({trip.rate_type.value})",
                    amount=base,
                )
            )
            subtotal += base
        if trip.fuel_surcharge:
            surcharge = billing.money(trip.fuel_surcharge)
            db.add(
                InvoiceLineItem(
                    invoice_id=invoice.id,
                    trip_id=trip.id,
                    description=f"{trip.reference_number} fuel surcharge",
                    amount=surcharge,
                )
            )
            subtotal += surcharge
        charges = (
            db.query(AccessorialCharge).filter(AccessorialCharge.trip_id == trip.id).all()
        )
        for charge in charges:
            amount = billing.money(charge.amount)
            label = charge.description or charge.type.value
            db.add(
                InvoiceLineItem(
                    invoice_id=invoice.id,
                    trip_id=trip.id,
                    description=f"{trip.reference_number} {charge.type.value}: {label}",
                    amount=amount,
                )
            )
            subtotal += amount
        trip.invoice_id = invoice.id

    invoice.subtotal = billing.money(subtotal)
    invoice.tax_amount = billing.money(subtotal * payload.tax_rate_percent / 100)
    invoice.total = billing.money(invoice.subtotal + invoice.tax_amount)
    commit_or_conflict(db, NUMBER_CONFLICT_MSG)
    db.refresh(invoice)
    return invoice


@router.get("/", response_model=Page[InvoiceResponse])
def list_invoices(
    status: InvoiceStatus | None = None,
    client_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    _refresh_company_statuses(db, current_user.company_id)
    query = (
        db.query(Invoice)
        .options(selectinload(Invoice.line_items), selectinload(Invoice.payments))
        .filter(Invoice.company_id == current_user.company_id)
        .order_by(Invoice.created_at.desc())
    )
    if status is not None:
        query = query.filter(Invoice.status == status)
    if client_id is not None:
        query = query.filter(Invoice.client_id == client_id)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/aging", response_model=AgingReport)
def aging_report(
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Outstanding balance grouped by days past due."""
    _refresh_company_statuses(db, current_user.company_id)
    now = datetime.now(UTC)
    open_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.company_id == current_user.company_id,
            Invoice.status.in_(
                [InvoiceStatus.sent, InvoiceStatus.partially_paid, InvoiceStatus.overdue]
            ),
        )
        .all()
    )
    buckets = {
        "current": [0, Decimal("0")],
        "0-30": [0, Decimal("0")],
        "31-60": [0, Decimal("0")],
        "61-90": [0, Decimal("0")],
        "90+": [0, Decimal("0")],
    }
    total_outstanding = Decimal("0")
    for invoice in open_invoices:
        balance = billing.invoice_balance(invoice)
        if balance <= 0:
            continue
        due_at = invoice.due_at
        if due_at is not None and due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=UTC)
        days_past = (now - due_at).days if due_at else 0
        if due_at is None or days_past < 0:
            label = "current"
        elif days_past <= 30:
            label = "0-30"
        elif days_past <= 60:
            label = "31-60"
        elif days_past <= 90:
            label = "61-90"
        else:
            label = "90+"
        buckets[label][0] += 1
        buckets[label][1] += balance
        total_outstanding += balance
    return AgingReport(
        as_of=now,
        buckets=[
            AgingBucket(label=label, invoice_count=count, outstanding=outstanding)
            for label, (count, outstanding) in buckets.items()
        ],
        total_outstanding=billing.money(total_outstanding),
    )


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    invoice = _get_or_404(invoice_id, db, current_user)
    billing.refresh_invoice_status(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


@router.post("/{invoice_id}/send", response_model=InvoiceResponse)
def send_invoice(
    invoice_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Mark a draft as sent: stamps issue date and due date from client terms.
    (Email/PDF delivery arrives in Phase 7.)"""
    invoice = _get_or_404(invoice_id, db, current_user)
    if invoice.status != InvoiceStatus.draft:
        raise HTTPException(
            status_code=409, detail=f"Only draft invoices can be sent (current: "
            f"{invoice.status.value})"
        )
    client = db.query(Client).filter(Client.id == invoice.client_id).first()
    invoice.issued_at = datetime.now(UTC)
    invoice.due_at = invoice.issued_at + timedelta(days=client.payment_terms_days)
    invoice.status = InvoiceStatus.sent

    company = db.query(Company).filter(Company.id == current_user.company_id).first()
    title = f"Invoice {invoice.invoice_number} from {company.name}"
    body = (
        f"Invoice {invoice.invoice_number} for {invoice.total} {invoice.currency} "
        f"is due on {invoice.due_at.date().isoformat()}."
    )
    if client.email:
        payload_pdf = pdf.invoice_pdf(invoice, company, client)
        notify.send_email(
            client.email,
            title,
            body,
            attachments=[(f"{invoice.invoice_number}.pdf", payload_pdf, "application/pdf")],
        )
    notify.notify_users(
        db,
        current_user.company_id,
        notify.admins(db, current_user.company_id),
        NotificationEvent.invoice_sent,
        title=title,
        body=body,
        entity_type="invoice",
        entity_id=invoice.id,
    )
    db.commit()
    db.refresh(invoice)
    return invoice


@router.post("/{invoice_id}/void", response_model=InvoiceResponse)
def void_invoice(
    invoice_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    invoice = _get_or_404(invoice_id, db, current_user)
    if invoice.payments:
        raise HTTPException(
            status_code=409, detail="An invoice with payments cannot be voided"
        )
    invoice.status = InvoiceStatus.void
    # voiding releases the trips so they can be re-invoiced
    db.query(Trip).filter(Trip.invoice_id == invoice.id).update({"invoice_id": None})
    db.commit()
    db.refresh(invoice)
    return invoice


@router.post("/{invoice_id}/payments", response_model=InvoiceResponse, status_code=201)
def record_payment(
    invoice_id: int,
    payload: PaymentCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    invoice = _get_or_404(invoice_id, db, current_user)
    if invoice.status in (InvoiceStatus.draft, InvoiceStatus.void):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot record payments on a {invoice.status.value} invoice",
        )
    balance = billing.invoice_balance(invoice)
    if billing.money(payload.amount) > balance:
        raise HTTPException(
            status_code=409,
            detail=f"Payment {payload.amount} exceeds outstanding balance {balance}",
        )
    db.add(
        Payment(
            **payload.model_dump(),
            invoice_id=invoice.id,
            company_id=current_user.company_id,
        )
    )
    db.flush()
    db.refresh(invoice)
    billing.refresh_invoice_status(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice
