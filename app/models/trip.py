# app/models/trip.py
import enum

from sqlalchemy import (
    Column,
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
from sqlalchemy.sql import func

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


class CargoType(enum.Enum):
    general = "general"
    refrigerated = "refrigerated"
    hazmat = "hazmat"
    oversized = "oversized"
    liquid = "liquid"


class RateType(enum.Enum):
    flat = "flat"
    per_km = "per_km"
    per_hour = "per_hour"


class TripEventType(enum.Enum):
    created = "created"
    assigned = "assigned"
    unassigned = "unassigned"
    status_changed = "status_changed"
    check_call = "check_call"
    note = "note"
    document_added = "document_added"
    override = "override"


class Trip(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "trips"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    reference_number = Column(String, nullable=False, index=True)
    overall_status = Column(
        Enum(TripStatus), nullable=False, default=TripStatus.planned, index=True
    )

    cargo_description = Column(String, nullable=True)
    cargo_weight_kg = Column(Float, nullable=True)
    cargo_type = Column(Enum(CargoType), nullable=False, default=CargoType.general)
    special_instructions = Column(String, nullable=True)

    bol_number = Column(String, nullable=True)
    po_number = Column(String, nullable=True)
    rate_confirmation_number = Column(String, nullable=True)

    rate_amount = Column(Numeric(12, 2), nullable=True)
    rate_type = Column(Enum(RateType), nullable=False, default=RateType.flat)
    fuel_surcharge = Column(Numeric(12, 2), nullable=True)
    currency = Column(String(3), nullable=False, default="USD")
    # set when the trip lands on an invoice; a trip can only be invoiced once
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True, index=True)

    client = relationship("Client")
    segments = relationship(
        "TripSegment",
        back_populates="trip",
        cascade="all, delete-orphan",
        order_by="TripSegment.sequence_order",
    )
    events = relationship(
        "TripEvent",
        back_populates="trip",
        cascade="all, delete-orphan",
        order_by="TripEvent.created_at",
    )

    # denormalized route summary for list views (additive API fields);
    # list endpoints selectinload segments/client so these stay one query
    @property
    def origin(self) -> str | None:
        return self.segments[0].origin if self.segments else None

    @property
    def destination(self) -> str | None:
        return self.segments[-1].destination if self.segments else None

    @property
    def segment_count(self) -> int:
        return len(self.segments)

    @property
    def total_distance_km(self) -> float | None:
        distances = [s.distance_km for s in self.segments if s.distance_km]
        return round(sum(distances), 1) if distances else None

    @property
    def client_name(self) -> str | None:
        return self.client.company_name if self.client else None

    __table_args__ = (
        UniqueConstraint("company_id", "reference_number", name="uq_trip_reference_company"),
    )


class TripSegment(TimestampMixin, Base):
    __tablename__ = "trip_segments"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=True, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    origin = Column(String, nullable=False)
    destination = Column(String, nullable=False)
    distance_km = Column(Float, nullable=True)
    # state/province/country the leg runs in; feeds the fuel-tax report until
    # per-jurisdiction GPS mileage arrives in Phase 8
    jurisdiction = Column(String, nullable=True)
    # geocoded endpoints — power geofencing and ETA math
    origin_lat = Column(Float, nullable=True)
    origin_lng = Column(Float, nullable=True)
    destination_lat = Column(Float, nullable=True)
    destination_lng = Column(Float, nullable=True)
    departure_time = Column(DateTime(timezone=True), nullable=True)
    arrival_time = Column(DateTime(timezone=True), nullable=True)
    pickup_window_start = Column(DateTime(timezone=True), nullable=True)
    pickup_window_end = Column(DateTime(timezone=True), nullable=True)
    delivery_window_start = Column(DateTime(timezone=True), nullable=True)
    delivery_window_end = Column(DateTime(timezone=True), nullable=True)
    notes = Column(String, nullable=True)
    status = Column(
        Enum(SegmentStatus), nullable=False, default=SegmentStatus.pending, index=True
    )
    sequence_order = Column(Integer, nullable=False)

    trip = relationship("Trip", back_populates="segments")
    truck = relationship("Truck")
    driver = relationship("Driver")


class TripEvent(Base):
    """Append-only activity log for a trip; rows are never updated or deleted."""

    __tablename__ = "trip_events"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False, index=True)
    segment_id = Column(Integer, ForeignKey("trip_segments.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    event_type = Column(Enum(TripEventType), nullable=False)
    old_value = Column(String, nullable=True)
    new_value = Column(String, nullable=True)
    note = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    trip = relationship("Trip", back_populates="events")
