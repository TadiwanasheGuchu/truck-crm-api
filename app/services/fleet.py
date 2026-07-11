# app/services/fleet.py
"""Compliance expiry rules, hours-of-service math, and maintenance-due logic."""
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.compliance import (
    CRITICAL_DOC_TYPES,
    ComplianceDocType,
    ComplianceDocument,
)
from app.models.duty import DutyLog, DutyStatus
from app.models.maintenance import MaintenanceSchedule
from app.models.truck import Truck

PERIOD_DAYS = {"day": 1, "week": 7, "month": 30}


def latest_expiry_per_type(
    db: Session,
    company_id: int,
    truck_id: int | None = None,
    driver_id: int | None = None,
) -> dict[ComplianceDocType, date]:
    """Newest expiry date per document type for one truck or driver.

    A renewed document supersedes older ones of the same type, so only the
    latest expiry matters."""
    query = db.query(
        ComplianceDocument.type, func.max(ComplianceDocument.expires_at)
    ).filter(ComplianceDocument.company_id == company_id)
    if truck_id is not None:
        query = query.filter(ComplianceDocument.truck_id == truck_id)
    if driver_id is not None:
        query = query.filter(ComplianceDocument.driver_id == driver_id)
    return dict(query.group_by(ComplianceDocument.type).all())


def expired_critical_documents(
    db: Session,
    company_id: int,
    truck_id: int | None = None,
    driver_id: int | None = None,
) -> list[tuple[ComplianceDocType, date]]:
    """Critical documents (licence, insurance) whose latest copy has expired."""
    today = datetime.now(UTC).date()
    latest = latest_expiry_per_type(db, company_id, truck_id=truck_id, driver_id=driver_id)
    return [
        (doc_type, expires)
        for doc_type, expires in latest.items()
        if doc_type in CRITICAL_DOC_TYPES and expires < today
    ]


def _overlap_hours(
    log_start: datetime, log_end: datetime, window_start: datetime, window_end: datetime
) -> float:
    start = max(log_start, window_start)
    end = min(log_end, window_end)
    if end <= start:
        return 0.0
    return (end - start).total_seconds() / 3600


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def duty_hours_summary(db: Session, company_id: int, driver_id: int, period: str) -> dict:
    """Total hours per duty status inside the rolling period, clipped to the
    window. Open quick-switch logs (no end yet) count up to now."""
    window_end = datetime.now(UTC)
    window_start = window_end - timedelta(days=PERIOD_DAYS[period])
    logs = (
        db.query(DutyLog)
        .filter(
            DutyLog.company_id == company_id,
            DutyLog.driver_id == driver_id,
            or_(DutyLog.ended_at >= window_start, DutyLog.ended_at.is_(None)),
            DutyLog.started_at <= window_end,
        )
        .all()
    )
    totals = {status.value: 0.0 for status in DutyStatus}
    for log in logs:
        ended = _as_utc(log.ended_at) if log.ended_at else window_end
        totals[log.status.value] += _overlap_hours(
            _as_utc(log.started_at), ended, window_start, window_end
        )
    return {status: round(hours, 2) for status, hours in totals.items()}


def hos_warnings(db: Session, company: Company, driver_id: int) -> list[str]:
    """Warnings when a driver is near (>=90% of) a company driving-hours limit."""
    warnings = []
    for period, limit in (
        ("day", company.hos_daily_driving_limit_hours),
        ("week", company.hos_weekly_driving_limit_hours),
    ):
        driven = duty_hours_summary(db, company.id, driver_id, period)["driving"]
        if limit and driven >= 0.9 * limit:
            warnings.append(
                f"Driver has {driven:g}h driving in the last {period} "
                f"(limit {limit:g}h)"
            )
    return warnings


def schedules_due(
    db: Session, company_id: int, within_days: int = 0, within_km: float = 0
) -> list[tuple[MaintenanceSchedule, str]]:
    """Schedules due or overdue, with the reason ('date', 'odometer' or both)."""
    today = datetime.now(UTC).date()
    schedules = (
        db.query(MaintenanceSchedule)
        .join(Truck, MaintenanceSchedule.truck_id == Truck.id)
        .filter(
            MaintenanceSchedule.company_id == company_id,
            Truck.deleted_at.is_(None),
        )
        .order_by(MaintenanceSchedule.next_due_date, MaintenanceSchedule.id)
        .all()
    )
    due = []
    for schedule in schedules:
        reasons = []
        if schedule.next_due_date is not None and schedule.next_due_date <= today + timedelta(
            days=within_days
        ):
            reasons.append("date")
        odometer = schedule.truck.current_odometer_km
        if (
            schedule.next_due_odometer_km is not None
            and odometer is not None
            and schedule.next_due_odometer_km <= odometer + within_km
        ):
            reasons.append("odometer")
        if reasons:
            due.append((schedule, "+".join(reasons)))
    return due
