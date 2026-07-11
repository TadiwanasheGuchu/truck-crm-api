# app/models/truck.py
import enum

from sqlalchemy import (
    Column,
    Date,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

from app.core.database import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin


class TruckStatus(enum.Enum):
    active = "active"
    maintenance = "maintenance"
    inactive = "inactive"


class Truck(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "trucks"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    plate_number = Column(String, nullable=False)
    vin = Column(String, nullable=True)
    model = Column(String, nullable=True)
    manufacturer = Column(String, nullable=True)
    year = Column(Integer, nullable=True)
    status = Column(Enum(TruckStatus), nullable=False, default=TruckStatus.active, index=True)
    # cumulative odometer reading; only ever increases (trip completion, maintenance)
    current_odometer_km = Column(Float, nullable=True)
    # max payload — makes "loaded 18.4t of 20t" honest instead of decorative
    capacity_kg = Column(Float, nullable=True)
    last_service_date = Column(Date, nullable=True)
    # vehicle id at the telematics provider (Samsara/Motive); enables sync matching
    telematics_id = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint("plate_number", "company_id", name="uq_plate_company"),
    )
