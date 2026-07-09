# app/models/incident.py
import enum

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class IncidentType(enum.Enum):
    accident = "accident"
    violation = "violation"
    breakdown = "breakdown"


class IncidentSeverity(enum.Enum):
    minor = "minor"
    major = "major"
    critical = "critical"


class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=True)
    type = Column(Enum(IncidentType), nullable=False)
    severity = Column(Enum(IncidentSeverity), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    description = Column(String, nullable=False)
    cost_estimate = Column(Numeric(12, 2), nullable=True)

    truck = relationship("Truck")
    driver = relationship("Driver")
