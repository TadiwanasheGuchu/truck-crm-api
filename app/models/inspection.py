# app/models/inspection.py
import enum

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.mixins import TimestampMixin


class InspectionType(enum.Enum):
    pre_trip = "pre_trip"
    post_trip = "post_trip"
    roadside = "roadside"


class InspectionReport(TimestampMixin, Base):
    """Driver vehicle inspection report (DVIR)."""

    __tablename__ = "inspection_reports"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    trip_segment_id = Column(Integer, ForeignKey("trip_segments.id"), nullable=True)
    type = Column(Enum(InspectionType), nullable=False)
    checklist = Column(JSON, nullable=True)
    defects_found = Column(Boolean, nullable=False, default=False)
    defects_description = Column(String, nullable=True)
    safe_to_operate = Column(Boolean, nullable=False)
    signed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    truck = relationship("Truck")
    driver = relationship("Driver")
