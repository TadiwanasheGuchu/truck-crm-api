# app/models/billing.py
import enum

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin
from app.models.trip import RateType


class ChargeType(enum.Enum):
    detention = "detention"
    lumper = "lumper"
    tolls = "tolls"
    extra_stop = "extra_stop"
    other = "other"


class AccessorialCharge(TimestampMixin, Base):
    """Extra billable line on a trip beyond the base rate."""

    __tablename__ = "accessorial_charges"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False, index=True)
    type = Column(Enum(ChargeType), nullable=False)
    description = Column(String, nullable=True)
    amount = Column(Numeric(12, 2), nullable=False)

    trip = relationship("Trip")


class ClientRate(TimestampMixin, Base):
    """Default pricing per client, optionally per lane (origin/destination pair).
    A row with origin/destination NULL is the client-wide default."""

    __tablename__ = "client_rates"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    origin = Column(String, nullable=True)
    destination = Column(String, nullable=True)
    rate_type = Column(Enum(RateType), nullable=False, default=RateType.flat)
    rate_amount = Column(Numeric(12, 2), nullable=False)

    client = relationship("Client")


class InvoiceStatus(enum.Enum):
    draft = "draft"
    sent = "sent"
    partially_paid = "partially_paid"
    paid = "paid"
    overdue = "overdue"
    void = "void"


class Invoice(TimestampMixin, Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    invoice_number = Column(String, nullable=False, index=True)
    status = Column(
        Enum(InvoiceStatus), nullable=False, default=InvoiceStatus.draft, index=True
    )
    subtotal = Column(Numeric(12, 2), nullable=False, default=0)
    tax_amount = Column(Numeric(12, 2), nullable=False, default=0)
    total = Column(Numeric(12, 2), nullable=False, default=0)
    currency = Column(String(3), nullable=False, default="USD")
    issued_at = Column(DateTime(timezone=True), nullable=True)
    due_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(String, nullable=True)

    client = relationship("Client")
    line_items = relationship(
        "InvoiceLineItem", back_populates="invoice", cascade="all, delete-orphan"
    )
    payments = relationship(
        "Payment", back_populates="invoice", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("company_id", "invoice_number", name="uq_invoice_number_company"),
    )


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=True)
    description = Column(String, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)

    invoice = relationship("Invoice", back_populates="line_items")


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False)
    method = Column(String, nullable=True)
    reference = Column(String, nullable=True)

    invoice = relationship("Invoice", back_populates="payments")
