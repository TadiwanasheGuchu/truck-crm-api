# app/routers/billing.py
"""Trip charges, client rates, and trip profitability."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.billing import AccessorialCharge, ClientRate
from app.models.client import Client
from app.models.finance import Expense, SettlementLine, SettlementLineType
from app.models.trip import Trip
from app.models.user import User
from app.schemas.billing import (
    AccessorialChargeCreate,
    AccessorialChargeResponse,
    ClientRateCreate,
    ClientRateResponse,
    TripProfitability,
)
from app.services import billing

router = APIRouter(tags=["Billing"])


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


# ---------- accessorial charges ----------


@router.post(
    "/trips/{trip_id}/charges", response_model=AccessorialChargeResponse, status_code=201
)
def add_charge(
    trip_id: int,
    payload: AccessorialChargeCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    if trip.invoice_id is not None:
        raise HTTPException(
            status_code=409, detail="Trip is already invoiced; void the invoice first"
        )
    charge = AccessorialCharge(
        **payload.model_dump(), trip_id=trip.id, company_id=current_user.company_id
    )
    db.add(charge)
    db.commit()
    db.refresh(charge)
    return charge


@router.get("/trips/{trip_id}/charges", response_model=list[AccessorialChargeResponse])
def list_charges(
    trip_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    trip = _get_trip_or_404(trip_id, db, current_user)
    return (
        db.query(AccessorialCharge)
        .filter(AccessorialCharge.trip_id == trip.id)
        .order_by(AccessorialCharge.id)
        .all()
    )


@router.delete("/trips/charges/{charge_id}", status_code=204)
def delete_charge(
    charge_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    charge = (
        db.query(AccessorialCharge)
        .filter(
            AccessorialCharge.id == charge_id,
            AccessorialCharge.company_id == current_user.company_id,
        )
        .first()
    )
    if not charge:
        raise HTTPException(status_code=404, detail="Charge not found")
    if charge.trip.invoice_id is not None:
        raise HTTPException(
            status_code=409, detail="Trip is already invoiced; void the invoice first"
        )
    db.delete(charge)
    db.commit()


# ---------- client rates ----------


@router.post(
    "/clients/{client_id}/rates", response_model=ClientRateResponse, status_code=201
)
def add_client_rate(
    client_id: int,
    payload: ClientRateCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    client = (
        db.query(Client)
        .filter(
            Client.id == client_id,
            Client.company_id == current_user.company_id,
            Client.deleted_at.is_(None),
        )
        .first()
    )
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    if (payload.origin is None) != (payload.destination is None):
        raise HTTPException(
            status_code=422,
            detail="Lane rates need both origin and destination; omit both for a default",
        )
    rate = ClientRate(
        **payload.model_dump(), client_id=client.id, company_id=current_user.company_id
    )
    db.add(rate)
    db.commit()
    db.refresh(rate)
    return rate


@router.get("/clients/{client_id}/rates", response_model=list[ClientRateResponse])
def list_client_rates(
    client_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    return (
        db.query(ClientRate)
        .filter(
            ClientRate.client_id == client_id,
            ClientRate.company_id == current_user.company_id,
        )
        .order_by(ClientRate.id)
        .all()
    )


@router.delete("/clients/rates/{rate_id}", status_code=204)
def delete_client_rate(
    rate_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    rate = (
        db.query(ClientRate)
        .filter(
            ClientRate.id == rate_id,
            ClientRate.company_id == current_user.company_id,
        )
        .first()
    )
    if not rate:
        raise HTTPException(status_code=404, detail="Rate not found")
    db.delete(rate)
    db.commit()


# ---------- profitability ----------


@router.get("/trips/{trip_id}/profitability", response_model=TripProfitability)
def trip_profitability(
    trip_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Revenue vs. allocated costs for one trip: margin and revenue per km."""
    trip = _get_trip_or_404(trip_id, db, current_user)

    base = billing.trip_base_revenue(trip)
    surcharge = billing.money(trip.fuel_surcharge or 0)
    accessorials = billing.money(
        db.query(func.coalesce(func.sum(AccessorialCharge.amount), 0))
        .filter(AccessorialCharge.trip_id == trip.id)
        .scalar()
    )
    revenue = billing.money(base + surcharge + accessorials)

    expenses = billing.money(
        db.query(func.coalesce(func.sum(Expense.amount), 0))
        .filter(Expense.trip_id == trip.id)
        .scalar()
    )
    segment_ids = [s.id for s in trip.segments]
    driver_pay = Decimal("0")
    if segment_ids:
        driver_pay = billing.money(
            db.query(func.coalesce(func.sum(SettlementLine.amount), 0))
            .filter(
                SettlementLine.trip_segment_id.in_(segment_ids),
                SettlementLine.type == SettlementLineType.earning,
            )
            .scalar()
        )

    margin = billing.money(revenue - expenses - driver_pay)
    distance = billing.trip_distance_km(trip)
    return TripProfitability(
        trip_id=trip.id,
        reference_number=trip.reference_number,
        currency=trip.currency,
        revenue=revenue,
        base_revenue=base,
        fuel_surcharge=surcharge,
        accessorials=accessorials,
        expenses=expenses,
        driver_pay=driver_pay,
        margin=margin,
        margin_percent=float(margin / revenue * 100) if revenue else None,
        distance_km=distance,
        revenue_per_km=billing.money(revenue / Decimal(str(distance))) if distance else None,
    )
