# app/routers/pdf.py
"""PDF endpoints: invoice, driver settlement statement, simple BOL."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.billing import Invoice
from app.models.client import Client
from app.models.company import Company
from app.models.driver import Driver
from app.models.finance import Settlement
from app.models.trip import Trip
from app.models.user import User, UserRole
from app.services import pdf

router = APIRouter(tags=["PDFs"])


def _pdf_response(payload: bytes, filename: str) -> Response:
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


def _company(db: Session, company_id: int) -> Company:
    return db.query(Company).filter(Company.id == company_id).first()


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(
    invoice_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id, Invoice.company_id == current_user.company_id)
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    client = db.query(Client).filter(Client.id == invoice.client_id).first()
    payload = pdf.invoice_pdf(invoice, _company(db, current_user.company_id), client)
    return _pdf_response(payload, f"{invoice.invoice_number}.pdf")


@router.get("/settlements/{settlement_id}/pdf")
def settlement_pdf(
    settlement_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settlement = (
        db.query(Settlement)
        .filter(
            Settlement.id == settlement_id,
            Settlement.company_id == current_user.company_id,
        )
        .first()
    )
    if not settlement:
        raise HTTPException(status_code=404, detail="Settlement not found")
    if (
        current_user.role == UserRole.driver
        and settlement.driver_id != current_user.driver_id
    ):
        raise HTTPException(status_code=404, detail="Settlement not found")
    driver = db.query(Driver).filter(Driver.id == settlement.driver_id).first()
    payload = pdf.settlement_pdf(
        settlement, _company(db, current_user.company_id), driver
    )
    return _pdf_response(payload, f"settlement-{settlement.id}.pdf")


@router.get("/trips/{trip_id}/bol.pdf")
def bol_pdf(
    trip_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = (
        db.query(Trip)
        .filter(
            Trip.id == trip_id,
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
        )
        .first()
    )
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    client = db.query(Client).filter(Client.id == trip.client_id).first()
    payload = pdf.bol_pdf(
        trip, _company(db, current_user.company_id), client, trip.segments
    )
    return _pdf_response(payload, f"{trip.reference_number}-bol.pdf")
