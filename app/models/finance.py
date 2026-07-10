# app/models/finance.py
import enum

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class ExpenseCategory(enum.Enum):
    fuel = "fuel"
    tolls = "tolls"
    repairs = "repairs"
    permits = "permits"
    insurance = "insurance"
    parking = "parking"
    other = "other"


class Expense(TimestampMixin, Base):
    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    category = Column(Enum(ExpenseCategory), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    description = Column(String, nullable=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=True, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=True, index=True)
    incurred_at = Column(DateTime(timezone=True), nullable=False)
    # driver-paid expenses become reimbursement lines on a settlement
    paid_by_driver = Column(Boolean, nullable=False, default=False)
    settlement_id = Column(Integer, ForeignKey("settlements.id"), nullable=True)
    receipt_file_id = Column(Integer, ForeignKey("file_objects.id"), nullable=True)


class FuelPurchase(TimestampMixin, Base):
    """Fuel by jurisdiction — the raw data that makes fuel-tax reporting possible."""

    __tablename__ = "fuel_purchases"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True)
    litres = Column(Float, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    odometer_km = Column(Float, nullable=True)
    jurisdiction = Column(String, nullable=False, index=True)
    purchased_at = Column(DateTime(timezone=True), nullable=False)
    vendor = Column(String, nullable=True)

    truck = relationship("Truck")


class SettlementStatus(enum.Enum):
    draft = "draft"
    approved = "approved"
    paid = "paid"


class SettlementLineType(enum.Enum):
    earning = "earning"
    reimbursement = "reimbursement"
    deduction = "deduction"


class Settlement(TimestampMixin, Base):
    __tablename__ = "settlements"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    status = Column(
        Enum(SettlementStatus), nullable=False, default=SettlementStatus.draft, index=True
    )
    gross_pay = Column(Numeric(12, 2), nullable=False, default=0)
    reimbursements_total = Column(Numeric(12, 2), nullable=False, default=0)
    deductions_total = Column(Numeric(12, 2), nullable=False, default=0)
    net_pay = Column(Numeric(12, 2), nullable=False, default=0)

    driver = relationship("Driver")
    lines = relationship(
        "SettlementLine", back_populates="settlement", cascade="all, delete-orphan"
    )


class SettlementLine(Base):
    __tablename__ = "settlement_lines"

    id = Column(Integer, primary_key=True, index=True)
    settlement_id = Column(Integer, ForeignKey("settlements.id"), nullable=False, index=True)
    type = Column(Enum(SettlementLineType), nullable=False)
    trip_segment_id = Column(Integer, ForeignKey("trip_segments.id"), nullable=True)
    expense_id = Column(Integer, ForeignKey("expenses.id"), nullable=True)
    description = Column(String, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)

    settlement = relationship("Settlement", back_populates="lines")

    __table_args__ = (
        # a completed segment can only ever be settled once
        UniqueConstraint("trip_segment_id", name="uq_settlement_line_segment"),
    )
