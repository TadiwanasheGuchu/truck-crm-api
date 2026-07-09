# app/models/trip.py
import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin


class TripStatus(enum.Enum):
    planned = "planned"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class SegmentStatus(enum.Enum):
    pending = "pending"
    assigned = "assigned"
    in_transit = "in_transit"
    completed = "completed"


class Trip(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "trips"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    overall_status = Column(
        Enum(TripStatus), nullable=False, default=TripStatus.planned, index=True
    )

    client = relationship("Client")
    segments = relationship(
        "TripSegment",
        back_populates="trip",
        cascade="all, delete-orphan",
        order_by="TripSegment.sequence_order",
    )


class TripSegment(TimestampMixin, Base):
    __tablename__ = "trip_segments"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    origin = Column(String, nullable=False)
    destination = Column(String, nullable=False)
    departure_time = Column(DateTime(timezone=True), nullable=True)
    arrival_time = Column(DateTime(timezone=True), nullable=True)
    status = Column(
        Enum(SegmentStatus), nullable=False, default=SegmentStatus.pending, index=True
    )
    sequence_order = Column(Integer, nullable=False)

    trip = relationship("Trip", back_populates="segments")
    truck = relationship("Truck")
    driver = relationship("Driver")
