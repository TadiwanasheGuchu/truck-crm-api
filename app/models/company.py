# app/models/company.py
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    subscription_plan = Column(String, nullable=False, default="free")

    users = relationship("User")
    trucks = relationship("Truck")
    drivers = relationship("Driver")
    clients = relationship("Client")
    trips = relationship("Trip")
