# app/models/trip.py
import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.sql import func

from app.core.database import Base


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


class Trip(Base):
    __tablename__ = "trips"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    overall_status = Column(
        Enum(TripStatus), nullable=False, default=TripStatus.planned)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class TripSegment(Base):
    __tablename__ = "trip_segments"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    origin = Column(String, nullable=False)
    destination = Column(String, nullable=False)
    departure_time = Column(DateTime(timezone=True), nullable=True)
    arrival_time = Column(DateTime(timezone=True), nullable=True)
    status = Column(Enum(SegmentStatus), nullable=False,
                    default=SegmentStatus.pending)
    sequence_order = Column(Integer, nullable=False)
