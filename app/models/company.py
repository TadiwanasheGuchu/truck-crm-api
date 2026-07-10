# app/models/company.py
from sqlalchemy import Boolean, Column, Float, Integer, String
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
    # when on, a trip must have a POD document before it can be invoiced
    require_pod_for_invoicing = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    users = relationship("User")
    trucks = relationship("Truck")
    drivers = relationship("Driver")
    clients = relationship("Client")
    trips = relationship("Trip")
