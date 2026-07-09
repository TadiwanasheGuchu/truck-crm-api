# app/models/company.py
from sqlalchemy import Column, Float, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    subscription_plan = Column(String, nullable=False, default="free")
    # hours-of-service warning thresholds; jurisdictions differ, so per-company
    hos_daily_driving_limit_hours = Column(
        Float, nullable=False, default=11.0, server_default="11"
    )
    hos_weekly_driving_limit_hours = Column(
        Float, nullable=False, default=60.0, server_default="60"
    )

    users = relationship("User")
    trucks = relationship("Truck")
    drivers = relationship("Driver")
    clients = relationship("Client")
    trips = relationship("Trip")
