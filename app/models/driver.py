# app/models/driver.py
import enum

from sqlalchemy import Column, Enum, ForeignKey, Integer, String

from app.core.database import Base


class DriverStatus(enum.Enum):
    available = "available"
    on_trip = "on_trip"
    inactive = "inactive"


class Driver(Base):
    __tablename__ = "drivers"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    full_name = Column(String, nullable=False)
    license_number = Column(String, nullable=False)
    phone = Column(String, nullable=True)
    status = Column(Enum(DriverStatus), nullable=False,
                    default=DriverStatus.available)
