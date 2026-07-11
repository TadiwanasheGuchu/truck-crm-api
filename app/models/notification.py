# app/models/notification.py
import enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.core.database import Base


class NotificationEvent(enum.Enum):
    invoice_sent = "invoice_sent"
    invoice_overdue = "invoice_overdue"
    document_expiring = "document_expiring"
    trip_assigned = "trip_assigned"
    trip_completed = "trip_completed"
    maintenance_due = "maintenance_due"
    trip_late = "trip_late"
    # customer portal (Phase 9)
    shipment_booked = "shipment_booked"
    shipment_picked_up = "shipment_picked_up"
    shipment_delivered = "shipment_delivered"
    quote_updated = "quote_updated"


class Notification(Base):
    """In-app notification feed; email/SMS delivery is recorded on the row."""

    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    event = Column(Enum(NotificationEvent), nullable=False)
    title = Column(String, nullable=False)
    body = Column(String, nullable=False)
    entity_type = Column(String, nullable=True)
    entity_id = Column(Integer, nullable=True)
    # one notification per (event, entity, threshold...) — re-running a scan is a no-op
    dedupe_key = Column(String, nullable=True, unique=True)
    emailed = Column(Boolean, nullable=False, default=False)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class NotificationPreference(Base):
    """Per-user, per-event channel opt-outs. Missing row = defaults (in-app + email)."""

    __tablename__ = "notification_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    event = Column(Enum(NotificationEvent), nullable=False)
    in_app = Column(Boolean, nullable=False, default=True)
    email = Column(Boolean, nullable=False, default=True)
    sms = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        UniqueConstraint("user_id", "event", name="uq_notification_pref_user_event"),
    )


class JobRun(Base):
    """Audit log for background jobs so failures are visible."""

    __tablename__ = "job_runs"

    id = Column(Integer, primary_key=True, index=True)
    job_name = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False)  # success / failed
    detail = Column(String, nullable=True)
    error = Column(String, nullable=True)
    ran_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
