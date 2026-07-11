# app/services/analytics.py
"""Company KPIs and per-entity reports.

Completion timestamps use `updated_at` of the completed row (exact completion
times arrive with richer event sourcing later); deadhead km is reported null —
empty-leg tracking does not exist yet.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.billing import Invoice, InvoiceStatus, Payment
from app.models.client import Client
from app.models.driver import Driver
from app.models.duty import DutyLog, DutyStatus
from app.models.finance import (
    Expense,
    FuelPurchase,
    SettlementLine,
    SettlementLineType,
)
from app.models.maintenance import MaintenanceRecord
from app.models.trip import SegmentStatus, Trip, TripSegment, TripStatus
from app.models.truck import Truck
from app.services import billing


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _default_range(date_from, date_to) -> tuple[datetime, datetime]:
    date_to = date_to or datetime.now(UTC)
    date_from = date_from or date_to - timedelta(days=30)
    return _as_utc(date_from), _as_utc(date_to)


def _completed_trips(db: Session, company_id: int, start, end) -> list[Trip]:
    return (
        db.query(Trip)
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            Trip.overall_status == TripStatus.completed,
            Trip.updated_at >= start,
            Trip.updated_at <= end,
        )
        .all()
    )


def _completed_segments(db: Session, company_id: int, start, end) -> list[TripSegment]:
    return (
        db.query(TripSegment)
        .join(Trip, TripSegment.trip_id == Trip.id)
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            TripSegment.status == SegmentStatus.completed,
            TripSegment.updated_at >= start,
            TripSegment.updated_at <= end,
        )
        .all()
    )


def _driver_pay_for_segments(db: Session, segment_ids: list[int]) -> Decimal:
    if not segment_ids:
        return Decimal("0")
    total = (
        db.query(func.coalesce(func.sum(SettlementLine.amount), 0))
        .filter(
            SettlementLine.trip_segment_id.in_(segment_ids),
            SettlementLine.type == SettlementLineType.earning,
        )
        .scalar()
    )
    return billing.money(total)


def dashboard(db: Session, company_id: int, date_from, date_to) -> dict:
    start, end = _default_range(date_from, date_to)
    trips = _completed_trips(db, company_id, start, end)
    segments = _completed_segments(db, company_id, start, end)

    revenue = billing.money(
        sum((billing.trip_total_revenue(db, t) for t in trips), Decimal("0"))
    )
    expenses = billing.money(
        db.query(func.coalesce(func.sum(Expense.amount), 0))
        .filter(
            Expense.company_id == company_id,
            Expense.incurred_at >= start,
            Expense.incurred_at <= end,
        )
        .scalar()
    )
    driver_pay = _driver_pay_for_segments(db, [s.id for s in segments])
    margin = billing.money(revenue - expenses - driver_pay)
    distance = sum(s.distance_km or 0 for s in segments)

    # utilization: truck-days with a rolling segment / (active trucks × days)
    active_days = {
        (s.truck_id, _as_utc(s.departure_time or s.updated_at).date())
        for s in segments
        if s.truck_id is not None
    }
    truck_count = (
        db.query(func.count(Truck.id))
        .filter(Truck.company_id == company_id, Truck.deleted_at.is_(None))
        .scalar()
    )
    day_span = max((end - start).days, 1)
    utilization = (
        round(len(active_days) / (truck_count * day_span) * 100, 1)
        if truck_count
        else None
    )

    windowed = [s for s in segments if s.delivery_window_end is not None]
    on_time = [
        s for s in windowed if _as_utc(s.updated_at) <= _as_utc(s.delivery_window_end)
    ]
    on_time_percent = round(len(on_time) / len(windowed) * 100, 1) if windowed else None

    funnel = dict(
        db.query(Trip.overall_status, func.count(Trip.id))
        .filter(
            Trip.company_id == company_id,
            Trip.deleted_at.is_(None),
            Trip.created_at >= start,
            Trip.created_at <= end,
        )
        .group_by(Trip.overall_status)
        .all()
    )

    open_invoices = (
        db.query(Invoice)
        .filter(
            Invoice.company_id == company_id,
            Invoice.status.in_(
                [InvoiceStatus.sent, InvoiceStatus.partially_paid, InvoiceStatus.overdue]
            ),
        )
        .all()
    )
    outstanding = billing.money(
        sum((billing.invoice_balance(i) for i in open_invoices), Decimal("0"))
    )
    overdue_count = sum(1 for i in open_invoices if i.status == InvoiceStatus.overdue)

    by_client: dict[int, Decimal] = {}
    for trip in trips:
        by_client[trip.client_id] = by_client.get(
            trip.client_id, Decimal("0")
        ) + billing.trip_total_revenue(db, trip)
    top_clients = []
    for client_id, client_revenue in sorted(
        by_client.items(), key=lambda kv: kv[1], reverse=True
    )[:5]:
        client = db.query(Client).filter(Client.id == client_id).first()
        top_clients.append(
            {
                "client_id": client_id,
                "client_name": client.company_name if client else "?",
                "revenue": str(billing.money(client_revenue)),
            }
        )

    return {
        "period_start": start,
        "period_end": end,
        "revenue": str(revenue),
        "expenses": str(expenses),
        "driver_pay": str(driver_pay),
        "margin": str(margin),
        "distance_km": round(distance, 1),
        "revenue_per_km": str(billing.money(revenue / Decimal(str(distance))))
        if distance
        else None,
        "cost_per_km": str(
            billing.money((expenses + driver_pay) / Decimal(str(distance)))
        )
        if distance
        else None,
        "fleet_utilization_percent": utilization,
        "deadhead_km_percent": None,  # empty-leg tracking not implemented yet
        "on_time_delivery_percent": on_time_percent,
        "trips_by_status": {status.value: count for status, count in funnel.items()},
        "completed_trips": len(trips),
        "receivables_outstanding": str(outstanding),
        "receivables_overdue_count": overdue_count,
        "top_clients": top_clients,
    }


def truck_report(db: Session, company_id: int, date_from, date_to) -> list[dict]:
    start, end = _default_range(date_from, date_to)
    segments = _completed_segments(db, company_id, start, end)
    trucks = (
        db.query(Truck)
        .filter(Truck.company_id == company_id, Truck.deleted_at.is_(None))
        .order_by(Truck.plate_number)
        .all()
    )
    rows = []
    for truck in trucks:
        my_segments = [s for s in segments if s.truck_id == truck.id]
        revenue = billing.money(
            sum(
                (billing._segment_revenue_share(db, s) for s in my_segments),
                Decimal("0"),
            )
        )
        expenses = billing.money(
            db.query(func.coalesce(func.sum(Expense.amount), 0))
            .filter(
                Expense.truck_id == truck.id,
                Expense.incurred_at >= start,
                Expense.incurred_at <= end,
            )
            .scalar()
        )
        fuel = billing.money(
            db.query(func.coalesce(func.sum(FuelPurchase.amount), 0))
            .filter(
                FuelPurchase.truck_id == truck.id,
                FuelPurchase.purchased_at >= start,
                FuelPurchase.purchased_at <= end,
            )
            .scalar()
        )
        maintenance = billing.money(
            db.query(func.coalesce(func.sum(MaintenanceRecord.cost), 0))
            .filter(
                MaintenanceRecord.truck_id == truck.id,
                MaintenanceRecord.created_at >= start,
                MaintenanceRecord.created_at <= end,
            )
            .scalar()
        )
        driver_pay = _driver_pay_for_segments(db, [s.id for s in my_segments])
        rows.append(
            {
                "truck_id": truck.id,
                "plate_number": truck.plate_number,
                "segments_completed": len(my_segments),
                "distance_km": round(sum(s.distance_km or 0 for s in my_segments), 1),
                "revenue": str(revenue),
                "expenses": str(expenses),
                "fuel_cost": str(fuel),
                "maintenance_cost": str(maintenance),
                "driver_pay": str(driver_pay),
                "margin": str(
                    billing.money(revenue - expenses - driver_pay)
                ),
            }
        )
    return rows


def driver_report(db: Session, company_id: int, date_from, date_to) -> list[dict]:
    start, end = _default_range(date_from, date_to)
    segments = _completed_segments(db, company_id, start, end)
    drivers = (
        db.query(Driver)
        .filter(Driver.company_id == company_id, Driver.deleted_at.is_(None))
        .order_by(Driver.full_name)
        .all()
    )
    rows = []
    for driver in drivers:
        my_segments = [s for s in segments if s.driver_id == driver.id]
        revenue = billing.money(
            sum(
                (billing._segment_revenue_share(db, s) for s in my_segments),
                Decimal("0"),
            )
        )
        pay = _driver_pay_for_segments(db, [s.id for s in my_segments])
        driving_hours = (
            db.query(DutyLog)
            .filter(
                DutyLog.driver_id == driver.id,
                DutyLog.status == DutyStatus.driving,
                DutyLog.started_at >= start,
                DutyLog.started_at <= end,
                DutyLog.ended_at.isnot(None),
            )
            .all()
        )
        hours = sum(
            (_as_utc(log.ended_at) - _as_utc(log.started_at)).total_seconds() / 3600
            for log in driving_hours
        )
        rows.append(
            {
                "driver_id": driver.id,
                "full_name": driver.full_name,
                "segments_completed": len(my_segments),
                "distance_km": round(sum(s.distance_km or 0 for s in my_segments), 1),
                "revenue_generated": str(revenue),
                "pay": str(pay),
                "driving_hours": round(hours, 2),
            }
        )
    return rows


def client_report(db: Session, company_id: int, date_from, date_to) -> list[dict]:
    start, end = _default_range(date_from, date_to)
    clients = (
        db.query(Client)
        .filter(Client.company_id == company_id, Client.deleted_at.is_(None))
        .order_by(Client.company_name)
        .all()
    )
    trips = _completed_trips(db, company_id, start, end)
    rows = []
    for client in clients:
        my_trips = [t for t in trips if t.client_id == client.id]
        revenue = billing.money(
            sum(
                (billing.trip_total_revenue(db, t) for t in my_trips), Decimal("0")
            )
        )
        booked = (
            db.query(func.count(Trip.id))
            .filter(
                Trip.client_id == client.id,
                Trip.deleted_at.is_(None),
                Trip.created_at >= start,
                Trip.created_at <= end,
            )
            .scalar()
        )
        # payment behaviour: average days between issue and payment receipt
        pay_pairs = (
            db.query(Payment.received_at, Invoice.issued_at)
            .join(Invoice, Payment.invoice_id == Invoice.id)
            .filter(
                Invoice.client_id == client.id,
                Invoice.issued_at.isnot(None),
                Payment.received_at >= start,
                Payment.received_at <= end,
            )
            .all()
        )
        day_counts = [
            (_as_utc(received) - _as_utc(issued)).days
            for received, issued in pay_pairs
        ]
        rows.append(
            {
                "client_id": client.id,
                "client_name": client.company_name,
                "trips_booked": booked,
                "trips_completed": len(my_trips),
                "revenue": str(revenue),
                "payments_received": len(day_counts),
                "avg_days_to_pay": round(sum(day_counts) / len(day_counts), 1)
                if day_counts
                else None,
            }
        )
    return rows
