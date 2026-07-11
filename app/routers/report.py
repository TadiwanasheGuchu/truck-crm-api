# app/routers/report.py
import csv
import io
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.audit import AuditLog
from app.models.finance import FuelPurchase
from app.models.trip import SegmentStatus, Trip, TripSegment
from app.models.user import User
from app.schemas.common import Page
from app.schemas.finance import (
    FuelEfficiencyReport,
    FuelTaxJurisdiction,
    FuelTaxReport,
)
from app.services import analytics, billing
from app.services.crud import paginate

router = APIRouter(prefix="/reports", tags=["Reports"])


def csv_response(rows: list[dict], filename: str) -> Response:
    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------- analytics (Phase 10) ----------


@router.get("/dashboard")
def dashboard(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Company KPIs for a date range (defaults: last 30 days)."""
    return analytics.dashboard(db, current_user.company_id, date_from, date_to)


@router.get("/trucks")
def trucks_report(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    format: Literal["json", "csv"] = "json",
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Per-truck profitability: revenue share, fuel, maintenance, margin."""
    rows = analytics.truck_report(db, current_user.company_id, date_from, date_to)
    if format == "csv":
        return csv_response(rows, "trucks-report.csv")
    return rows


@router.get("/drivers")
def drivers_report(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    format: Literal["json", "csv"] = "json",
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Per-driver output: segments, km, revenue generated, pay, driving hours."""
    rows = analytics.driver_report(db, current_user.company_id, date_from, date_to)
    if format == "csv":
        return csv_response(rows, "drivers-report.csv")
    return rows


@router.get("/clients")
def clients_report(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    format: Literal["json", "csv"] = "json",
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Per-client volume, revenue and payment behaviour."""
    rows = analytics.client_report(db, current_user.company_id, date_from, date_to)
    if format == "csv":
        return csv_response(rows, "clients-report.csv")
    return rows


@router.get("/audit-log")
def audit_log(
    entity_type: str | None = None,
    action: Literal["insert", "update", "delete"] | None = None,
    user_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Page[dict]:
    """Every mutation with actor and before/after diff (admins only)."""
    query = (
        db.query(AuditLog)
        .filter(AuditLog.company_id == current_user.company_id)
        .order_by(AuditLog.id.desc())
    )
    if entity_type is not None:
        query = query.filter(AuditLog.entity_type == entity_type)
    if action is not None:
        query = query.filter(AuditLog.action == action)
    if user_id is not None:
        query = query.filter(AuditLog.user_id == user_id)
    items, total = paginate(query, limit, offset)
    rows = [
        {
            "id": row.id,
            "user_id": row.user_id,
            "action": row.action,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "changes": row.changes,
            "created_at": row.created_at,
        }
        for row in items
    ]
    return Page(items=rows, total=total, limit=limit, offset=offset)


@router.get("/fuel-tax", response_model=None)
def fuel_tax_report(
    quarter: str,
    format: Literal["json", "csv"] = "json",
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Litres purchased and km travelled per jurisdiction for a quarter.
    Distance uses segment jurisdictions until Phase 8 brings GPS mileage."""
    start, end = billing.parse_quarter(quarter)

    fuel_rows = (
        db.query(
            FuelPurchase.jurisdiction,
            func.sum(FuelPurchase.litres),
            func.sum(FuelPurchase.amount),
        )
        .filter(
            FuelPurchase.company_id == current_user.company_id,
            FuelPurchase.purchased_at >= start,
            FuelPurchase.purchased_at < end,
        )
        .group_by(FuelPurchase.jurisdiction)
        .all()
    )

    distance_rows = (
        db.query(TripSegment.jurisdiction, func.sum(TripSegment.distance_km))
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == current_user.company_id,
            Trip.deleted_at.is_(None),
            TripSegment.status == SegmentStatus.completed,
            TripSegment.jurisdiction.isnot(None),
            TripSegment.updated_at >= start,
            TripSegment.updated_at < end,
        )
        .group_by(TripSegment.jurisdiction)
        .all()
    )
    distance_by_jurisdiction = {row[0]: row[1] or 0 for row in distance_rows}

    jurisdictions = []
    seen = set()
    for name, litres, cost in fuel_rows:
        seen.add(name)
        jurisdictions.append(
            FuelTaxJurisdiction(
                jurisdiction=name,
                litres=round(litres or 0, 2),
                fuel_cost=billing.money(cost or 0),
                distance_km=round(distance_by_jurisdiction.get(name, 0), 2),
            )
        )
    for name, distance in distance_by_jurisdiction.items():
        if name not in seen:
            jurisdictions.append(
                FuelTaxJurisdiction(
                    jurisdiction=name,
                    litres=0,
                    fuel_cost=billing.money(0),
                    distance_km=round(distance, 2),
                )
            )
    jurisdictions.sort(key=lambda j: j.jurisdiction)

    report = FuelTaxReport(
        quarter=quarter.upper(),
        period_start=start,
        period_end=end,
        jurisdictions=jurisdictions,
        total_litres=round(sum(j.litres for j in jurisdictions), 2),
        total_distance_km=round(sum(j.distance_km for j in jurisdictions), 2),
    )
    if format == "csv":
        return csv_response(
            [j.model_dump(mode="json") for j in report.jurisdictions],
            f"fuel-tax-{report.quarter}.csv",
        )
    return report


@router.get("/fuel-efficiency", response_model=FuelEfficiencyReport)
def fuel_efficiency(
    truck_id: int,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Consumption and cost per km from odometer readings at fill-ups.
    Needs at least two fuel purchases with odometer readings."""
    query = db.query(FuelPurchase).filter(
        FuelPurchase.company_id == current_user.company_id,
        FuelPurchase.truck_id == truck_id,
        FuelPurchase.odometer_km.isnot(None),
    )
    if date_from is not None:
        query = query.filter(FuelPurchase.purchased_at >= date_from)
    if date_to is not None:
        query = query.filter(FuelPurchase.purchased_at <= date_to)
    purchases = query.order_by(FuelPurchase.odometer_km).all()

    if len(purchases) < 2:
        return FuelEfficiencyReport(
            truck_id=truck_id,
            purchases_counted=len(purchases),
            distance_km=None,
            litres=None,
            litres_per_100km=None,
            cost_per_km=None,
        )

    distance = purchases[-1].odometer_km - purchases[0].odometer_km
    if distance <= 0:
        raise HTTPException(
            status_code=409, detail="Odometer readings do not increase over the period"
        )
    # fuel in the first fill-up was burned before the measured window
    litres = sum(p.litres for p in purchases[1:])
    cost = sum((billing.money(p.amount) for p in purchases[1:]), start=billing.money(0))
    return FuelEfficiencyReport(
        truck_id=truck_id,
        purchases_counted=len(purchases),
        distance_km=round(distance, 2),
        litres=round(litres, 2),
        litres_per_100km=round(litres / distance * 100, 2),
        cost_per_km=billing.money(cost / billing.money(str(distance))),
    )
