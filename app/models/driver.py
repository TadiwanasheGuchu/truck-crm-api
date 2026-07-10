# app/models/driver.py
import enum

from sqlalchemy import (
    Column,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)

from app.core.database import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin


class DriverStatus(enum.Enum):
    available = "available"
    on_trip = "on_trip"
    off_duty = "off_duty"
    inactive = "inactive"


class PayType(enum.Enum):
    per_km = "per_km"
    percentage_of_revenue = "percentage_of_revenue"
    hourly = "hourly"
    fixed = "fixed"


class Driver(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "drivers"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    full_name = Column(String, nullable=False)
    license_number = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    status = Column(
        Enum(DriverStatus), nullable=False, default=DriverStatus.available, index=True
    )
    pay_type = Column(Enum(PayType), nullable=True)
    # per_km: rate per km | percentage_of_revenue: percent (e.g. 25 = 25%)
    # hourly: rate per hour | fixed: amount per settlement period
    pay_rate = Column(Numeric(12, 2), nullable=True)
    # driver id at the telematics provider; enables HOS sync matching
    telematics_id = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint("company_id", "license_number", name="uq_driver_license_company"),
    )
