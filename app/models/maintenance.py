# app/models/maintenance.py
import enum

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class MaintenanceType(enum.Enum):
    service = "service"
    repair = "repair"
    tire = "tire"
    inspection = "inspection"


class MaintenanceStatus(enum.Enum):
    open = "open"
    completed = "completed"


class MaintenanceRecord(TimestampMixin, Base):
    __tablename__ = "maintenance_records"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    type = Column(Enum(MaintenanceType), nullable=False)
    status = Column(
        Enum(MaintenanceStatus), nullable=False, default=MaintenanceStatus.completed, index=True
    )
    description = Column(String, nullable=False)
    odometer_km = Column(Float, nullable=True)
    cost = Column(Numeric(12, 2), nullable=True)
    vendor = Column(String, nullable=True)
    performed_at = Column(DateTime(timezone=True), nullable=True)
    invoice_file_id = Column(Integer, ForeignKey("file_objects.id"), nullable=True)

    truck = relationship("Truck")


class MaintenanceSchedule(TimestampMixin, Base):
    """Recurring maintenance rule per truck: every N km and/or every N days."""

    __tablename__ = "maintenance_schedules"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    description = Column(String, nullable=False)
    interval_km = Column(Float, nullable=True)
    interval_days = Column(Integer, nullable=True)
    next_due_odometer_km = Column(Float, nullable=True)
    next_due_date = Column(Date, nullable=True)

    truck = relationship("Truck")
