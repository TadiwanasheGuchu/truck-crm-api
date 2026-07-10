# app/services/jobs.py
"""Background jobs: daily scans behind a registry, each run logged to job_runs.

APScheduler runs these in-process on a cron schedule. Job ids are stable and
re-registered with replace_existing=True, so an app restart neither duplicates
nor loses schedules. The functions take a session, so tests and the manual
/jobs endpoints can run them directly.
"""
import logging
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.billing import Invoice, InvoiceStatus
from app.models.company import Company
from app.models.compliance import ComplianceDocument
from app.models.notification import JobRun, NotificationEvent
from app.services import billing, notify, tracking
from app.services.fleet import schedules_due

logger = logging.getLogger("truck_crm.jobs")

EXPIRY_THRESHOLDS = (7, 14, 30)


def document_expiry_scan(db: Session) -> str:
    """Warn admins once per document per 30/14/7-day threshold."""
    today = datetime.now(UTC).date()
    sent = 0
    documents = db.query(ComplianceDocument).all()
    latest: dict[tuple, ComplianceDocument] = {}
    for doc in documents:
        owner = ("t", doc.truck_id) if doc.truck_id else ("d", doc.driver_id)
        key = (doc.company_id, owner, doc.type)
        if key not in latest or doc.expires_at > latest[key].expires_at:
            latest[key] = doc

    for doc in latest.values():
        days_left = (doc.expires_at - today).days
        if not 0 <= days_left <= max(EXPIRY_THRESHOLDS):
            continue
        threshold = min(t for t in EXPIRY_THRESHOLDS if days_left <= t)
        owner_label = (
            f"truck #{doc.truck_id}" if doc.truck_id else f"driver #{doc.driver_id}"
        )
        created = notify.notify_users(
            db,
            doc.company_id,
            notify.admins(db, doc.company_id),
            NotificationEvent.document_expiring,
            title=f"{doc.type.value} expires in {days_left} day(s)",
            body=(
                f"{doc.type.value} for {owner_label} expires on "
                f"{doc.expires_at.isoformat()}."
            ),
            entity_type="compliance_document",
            entity_id=doc.id,
            dedupe_key=f"doc-expiry:{doc.id}:{threshold}",
        )
        sent += len(created)
    db.commit()
    return f"{sent} notification(s)"


def overdue_invoice_scan(db: Session) -> str:
    """Flip overdue invoices and remind the client weekly while unpaid."""
    now = datetime.now(UTC)
    reminded = 0
    candidates = (
        db.query(Invoice)
        .filter(
            Invoice.status.in_(
                [InvoiceStatus.sent, InvoiceStatus.partially_paid, InvoiceStatus.overdue]
            ),
            Invoice.due_at.isnot(None),
        )
        .all()
    )
    for invoice in candidates:
        billing.refresh_invoice_status(invoice)
        if invoice.status != InvoiceStatus.overdue:
            continue
        due_at = invoice.due_at
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=UTC)
        week_bucket = max((now - due_at).days // 7, 0)
        balance = billing.invoice_balance(invoice)
        title = f"Invoice {invoice.invoice_number} is overdue"
        body = (
            f"Invoice {invoice.invoice_number} ({balance} {invoice.currency} "
            f"outstanding) was due on {due_at.date().isoformat()}."
        )
        created = notify.notify_users(
            db,
            invoice.company_id,
            notify.admins(db, invoice.company_id),
            NotificationEvent.invoice_overdue,
            title=title,
            body=body,
            entity_type="invoice",
            entity_id=invoice.id,
            # escalation cadence: a fresh reminder every 7 days past due
            dedupe_key=f"invoice-overdue:{invoice.id}:week{week_bucket}",
        )
        if created and invoice.client.email:
            notify.send_email(invoice.client.email, title, body)
        reminded += len(created)
    db.commit()
    return f"{reminded} reminder(s)"


def maintenance_due_scan(db: Session) -> str:
    """Tell admins when a maintenance schedule comes due; re-fires after it moves."""
    sent = 0
    for (company_id,) in db.query(Company.id).all():
        for schedule, reason in schedules_due(db, company_id):
            due_marker = (
                f"{schedule.next_due_date}|{schedule.next_due_odometer_km}"
            )
            created = notify.notify_users(
                db,
                company_id,
                notify.admins(db, company_id),
                NotificationEvent.maintenance_due,
                title=f"Maintenance due: {schedule.description}",
                body=(
                    f"{schedule.description} for {schedule.truck.plate_number} "
                    f"is due ({reason})."
                ),
                entity_type="maintenance_schedule",
                entity_id=schedule.id,
                dedupe_key=f"maintenance-due:{schedule.id}:{due_marker}",
            )
            sent += len(created)
    db.commit()
    return f"{sent} notification(s)"


JOBS = {
    "document_expiry_scan": document_expiry_scan,
    "overdue_invoice_scan": overdue_invoice_scan,
    "maintenance_due_scan": maintenance_due_scan,
    "late_trip_scan": tracking.late_trip_scan,
    "thin_location_pings": tracking.thin_location_pings,
    "telematics_sync": tracking.telematics_sync,
}

# how often each job fires when the in-process scheduler is enabled
SCHEDULES: dict[str, dict] = {
    "document_expiry_scan": {"trigger": "cron", "hour": 6, "minute": 0},
    "overdue_invoice_scan": {"trigger": "cron", "hour": 6, "minute": 10},
    "maintenance_due_scan": {"trigger": "cron", "hour": 6, "minute": 20},
    "late_trip_scan": {"trigger": "interval", "minutes": 15},
    "thin_location_pings": {"trigger": "cron", "hour": 4, "minute": 0},
    "telematics_sync": {"trigger": "cron", "hour": 2, "minute": 0},
}


def run_job(db: Session, name: str) -> JobRun:
    """Run a registered job and record the outcome."""
    fn = JOBS[name]
    try:
        detail = fn(db)
        run = JobRun(job_name=name, status="success", detail=detail)
    except Exception as exc:  # noqa: BLE001 — failures must land in the log table
        db.rollback()
        logger.exception("job %s failed", name)
        run = JobRun(job_name=name, status="failed", error=str(exc)[:2000])
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _run_with_own_session(name: str) -> None:
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        run_job(db, name)
    finally:
        db.close()


def start_scheduler():
    """Register daily jobs. Stable ids + replace_existing make restarts safe."""
    if not settings.ENABLE_SCHEDULER:
        return None
    from apscheduler.schedulers.background import BackgroundScheduler

    scheduler = BackgroundScheduler(timezone="UTC")
    for name in JOBS:
        schedule = dict(SCHEDULES[name])
        trigger = schedule.pop("trigger")
        scheduler.add_job(
            _run_with_own_session,
            trigger,
            args=[name],
            id=name,
            replace_existing=True,
            **schedule,
        )
    scheduler.start()
    logger.info("scheduler started with jobs: %s", ", ".join(JOBS))
    return scheduler
