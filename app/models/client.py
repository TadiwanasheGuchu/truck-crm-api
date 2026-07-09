# app/models/client.py
from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint

from app.core.database import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin


class Client(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    company_name = Column(String, nullable=False)
    contact_person = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    email = Column(String, nullable=True)
    address = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint("company_id", "company_name", name="uq_client_name_company"),
    )
