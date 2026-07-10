# app/models/tracking.py
import enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class PingSource(enum.Enum):
    driver_app = "driver_app"
    telematics = "telematics"


class LocationPing(Base):
    """A GPS position report. Unique per (truck, recorded_at) so bursty,
    partially duplicate batches from phones ingest idempotently."""

    __tablename__ = "location_pings"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True)
    trip_segment_id = Column(
        Integer, ForeignKey("trip_segments.id"), nullable=True, index=True
    )
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    speed_kph = Column(Float, nullable=True)
    heading = Column(Float, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, index=True)
    source = Column(Enum(PingSource), nullable=False, default=PingSource.driver_app)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    truck = relationship("Truck")

    __table_args__ = (
        UniqueConstraint("truck_id", "recorded_at", name="uq_ping_truck_recorded_at"),
    )


class TelematicsConfig(Base):
    """Per-company telematics/ELD provider credentials (token encrypted at rest)."""

    __tablename__ = "telematics_configs"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer, ForeignKey("companies.id"), nullable=False, unique=True, index=True
    )
    provider = Column(String, nullable=False)  # samsara / mock
    api_token_encrypted = Column(String, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
