# app/services/billing.py
"""Money math: trip revenue, invoice lifecycle, settlements, fuel-tax grouping."""
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.billing import AccessorialCharge, ClientRate, Invoice, InvoiceStatus
from app.models.driver import Driver, PayType
from app.models.duty import DutyLog, DutyStatus
from app.models.finance import (
    Expense,
    Settlement,
    SettlementLine,
    SettlementLineType,
)
from app.models.trip import RateType, SegmentStatus, Trip, TripSegment

TWO_PLACES = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def trip_distance_km(trip: Trip) -> float:
    return sum(s.distance_km or 0 for s in trip.segments)


def trip_base_revenue(trip: Trip) -> Decimal:
    """Base revenue from the trip's rate. per_km multiplies by total segment
    distance; per_hour has no tracked hours yet, so the rate is taken as the
    agreed total (same as flat) until Phase 8 brings actual hours."""
    if trip.rate_amount is None:
        return Decimal("0")
    if trip.rate_type == RateType.per_km:
        return money(Decimal(str(trip_distance_km(trip))) * trip.rate_amount)
    return money(trip.rate_amount)


def trip_total_revenue(db: Session, trip: Trip) -> Decimal:
    total = trip_base_revenue(trip)
    if trip.fuel_surcharge is not None:
        total += money(trip.fuel_surcharge)
    charges = (
        db.query(AccessorialCharge).filter(AccessorialCharge.trip_id == trip.id).all()
    )
    for charge in charges:
        total += money(charge.amount)
    return money(total)


def next_invoice_number(db: Session, company_id: int) -> str:
    year = datetime.now(UTC).year
    prefix = f"INV-{year}-"
    latest = (
        db.query(Invoice.invoice_number)
        .filter(Invoice.company_id == company_id, Invoice.invoice_number.like(f"{prefix}%"))
        .order_by(Invoice.invoice_number.desc())
        .first()
    )
    seq = 1
    if latest:
        try:
            seq = int(latest[0].removeprefix(prefix)) + 1
        except ValueError:
            seq = 1
    return f"{prefix}{seq:04d}"


def invoice_paid_total(invoice: Invoice) -> Decimal:
    return money(sum((money(p.amount) for p in invoice.payments), Decimal("0")))


def invoice_balance(invoice: Invoice) -> Decimal:
    return money(money(invoice.total) - invoice_paid_total(invoice))


def refresh_invoice_status(invoice: Invoice) -> None:
    """Derive status from balance and due date. Draft and void are sticky."""
    if invoice.status in (InvoiceStatus.draft, InvoiceStatus.void):
        return
    balance = invoice_balance(invoice)
    if balance <= 0:
        invoice.status = InvoiceStatus.paid
        return
    overdue = invoice.due_at is not None and _as_utc(invoice.due_at) < datetime.now(UTC)
    if overdue:
        invoice.status = InvoiceStatus.overdue
    elif invoice_paid_total(invoice) > 0:
        invoice.status = InvoiceStatus.partially_paid
    else:
        invoice.status = InvoiceStatus.sent


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def overdue_invoices(db: Session, company_id: int, client_id: int) -> list[Invoice]:
    now = datetime.now(UTC)
    candidates = (
        db.query(Invoice)
        .filter(
            Invoice.company_id == company_id,
            Invoice.client_id == client_id,
            Invoice.status.notin_([InvoiceStatus.draft, InvoiceStatus.void, InvoiceStatus.paid]),
            Invoice.due_at.isnot(None),
        )
        .all()
    )
    return [
        inv
        for inv in candidates
        if _as_utc(inv.due_at) < now and invoice_balance(inv) > 0
    ]


def resolve_client_rate(
    db: Session, company_id: int, client_id: int, origin: str | None = None,
    destination: str | None = None,
) -> ClientRate | None:
    """Most specific rate wins: exact lane, then the client-wide default."""
    if origin and destination:
        lane = (
            db.query(ClientRate)
            .filter(
                ClientRate.company_id == company_id,
                ClientRate.client_id == client_id,
                ClientRate.origin == origin,
                ClientRate.destination == destination,
            )
            .first()
        )
        if lane:
            return lane
    return (
        db.query(ClientRate)
        .filter(
            ClientRate.company_id == company_id,
            ClientRate.client_id == client_id,
            ClientRate.origin.is_(None),
            ClientRate.destination.is_(None),
        )
        .first()
    )


def parse_quarter(quarter: str) -> tuple[datetime, datetime]:
    """'2026-Q3' -> (start, end) datetimes in UTC."""
    try:
        year_str, q_str = quarter.upper().split("-Q")
        year, q = int(year_str), int(q_str)
        if not 1 <= q <= 4:
            raise ValueError
    except ValueError:
        raise HTTPException(
            status_code=422, detail="quarter must look like 2026-Q3"
        ) from None
    start = datetime(year, 3 * (q - 1) + 1, 1, tzinfo=UTC)
    end = datetime(year + 1, 1, 1, tzinfo=UTC) if q == 4 else datetime(
        year, 3 * q + 1, 1, tzinfo=UTC
    )
    return start, end


# ---------- settlements ----------


def _segment_revenue_share(db: Session, segment: TripSegment) -> Decimal:
    """A segment's share of its trip's revenue, split by distance when known,
    otherwise evenly across the trip's segments."""
    trip = segment.trip
    revenue = trip_total_revenue(db, trip)
    if revenue == 0:
        return Decimal("0")
    total_distance = trip_distance_km(trip)
    if total_distance and segment.distance_km:
        return money(revenue * Decimal(str(segment.distance_km / total_distance)))
    count = len(trip.segments) or 1
    return money(revenue / count)


def build_earning_lines(
    db: Session,
    driver: Driver,
    settlement: Settlement,
    period_start: date,
    period_end: date,
) -> list[SettlementLine]:
    """Earning lines for a settlement period, by the driver's pay type.
    Per-segment pay types only touch completed segments not settled before."""
    if driver.pay_type is None or driver.pay_rate is None:
        raise HTTPException(
            status_code=409,
            detail="Driver has no pay configuration (pay_type/pay_rate)",
        )
    lines: list[SettlementLine] = []

    if driver.pay_type in (PayType.per_km, PayType.percentage_of_revenue):
        already_settled = db.query(SettlementLine.trip_segment_id).filter(
            SettlementLine.trip_segment_id.isnot(None)
        )
        segments = (
            db.query(TripSegment)
            .join(Trip, TripSegment.trip_id == Trip.id)
            .filter(
                Trip.company_id == driver.company_id,
                Trip.deleted_at.is_(None),
                TripSegment.driver_id == driver.id,
                TripSegment.status == SegmentStatus.completed,
                TripSegment.id.notin_(already_settled),
            )
            .order_by(TripSegment.id)
            .all()
        )
        for segment in segments:
            if driver.pay_type == PayType.per_km:
                if not segment.distance_km:
                    continue
                amount = money(Decimal(str(segment.distance_km)) * driver.pay_rate)
                description = (
                    f"{segment.origin} -> {segment.destination}: "
                    f"{segment.distance_km:g} km @ {driver.pay_rate}"
                )
            else:
                share = _segment_revenue_share(db, segment)
                amount = money(share * driver.pay_rate / 100)
                description = (
                    f"{segment.origin} -> {segment.destination}: "
                    f"{driver.pay_rate}% of {share}"
                )
            lines.append(
                SettlementLine(
                    type=SettlementLineType.earning,
                    trip_segment_id=segment.id,
                    description=description,
                    amount=amount,
                )
            )
    elif driver.pay_type == PayType.hourly:
        window_start = datetime.combine(period_start, datetime.min.time(), tzinfo=UTC)
        window_end = datetime.combine(
            period_end + timedelta(days=1), datetime.min.time(), tzinfo=UTC
        )
        logs = (
            db.query(DutyLog)
            .filter(
                DutyLog.company_id == driver.company_id,
                DutyLog.driver_id == driver.id,
                DutyLog.status.in_([DutyStatus.driving, DutyStatus.on_duty]),
                DutyLog.started_at >= window_start,
                DutyLog.ended_at < window_end,
            )
            .all()
        )
        hours = sum(
            (_as_utc(log.ended_at) - _as_utc(log.started_at)).total_seconds() / 3600
            for log in logs
        )
        if hours > 0:
            lines.append(
                SettlementLine(
                    type=SettlementLineType.earning,
                    description=f"{hours:.2f} duty hours @ {driver.pay_rate}/h",
                    amount=money(Decimal(str(hours)) * driver.pay_rate),
                )
            )
    else:  # fixed
        lines.append(
            SettlementLine(
                type=SettlementLineType.earning,
                description=f"Fixed pay {period_start} to {period_end}",
                amount=money(driver.pay_rate),
            )
        )
    return lines


def build_reimbursement_lines(
    db: Session, driver: Driver, period_start: date, period_end: date
) -> list[tuple[SettlementLine, Expense]]:
    window_start = datetime.combine(period_start, datetime.min.time(), tzinfo=UTC)
    window_end = datetime.combine(
        period_end + timedelta(days=1), datetime.min.time(), tzinfo=UTC
    )
    expenses = (
        db.query(Expense)
        .filter(
            Expense.company_id == driver.company_id,
            Expense.driver_id == driver.id,
            Expense.paid_by_driver.is_(True),
            Expense.settlement_id.is_(None),
            Expense.incurred_at >= window_start,
            Expense.incurred_at < window_end,
        )
        .all()
    )
    pairs = []
    for expense in expenses:
        line = SettlementLine(
            type=SettlementLineType.reimbursement,
            expense_id=expense.id,
            description=f"Reimbursement: {expense.category.value}"
            + (f" — {expense.description}" if expense.description else ""),
            amount=money(expense.amount),
        )
        pairs.append((line, expense))
    return pairs


def recompute_settlement_totals(settlement: Settlement) -> None:
    gross = sum(
        (money(line.amount) for line in settlement.lines
         if line.type == SettlementLineType.earning),
        Decimal("0"),
    )
    reimbursements = sum(
        (money(line.amount) for line in settlement.lines
         if line.type == SettlementLineType.reimbursement),
        Decimal("0"),
    )
    deductions = sum(
        (money(line.amount) for line in settlement.lines
         if line.type == SettlementLineType.deduction),
        Decimal("0"),
    )
    settlement.gross_pay = money(gross)
    settlement.reimbursements_total = money(reimbursements)
    settlement.deductions_total = money(deductions)
    settlement.net_pay = money(gross + reimbursements - deductions)
