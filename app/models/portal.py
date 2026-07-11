# app/models/portal.py
import enum

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base
from app.models.mixins import TimestampMixin


class QuoteStatus(enum.Enum):
    pending = "pending"
    quoted = "quoted"
    accepted = "accepted"
    rejected = "rejected"
    converted = "converted"


class QuoteRequest(TimestampMixin, Base):
    """A client user's booking request; dispatch quotes it and converts to a trip."""

    __tablename__ = "quote_requests"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    origin = Column(String, nullable=False)
    destination = Column(String, nullable=False)
    cargo_description = Column(String, nullable=True)
    cargo_weight_kg = Column(Float, nullable=True)
    requested_date = Column(Date, nullable=True)
    notes = Column(String, nullable=True)
    status = Column(
        Enum(QuoteStatus), nullable=False, default=QuoteStatus.pending, index=True
    )
    quoted_amount = Column(Numeric(12, 2), nullable=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=True)

    client = relationship("Client")


class DeviceToken(Base):
    """A mobile device registered for push notifications."""

    __tablename__ = "device_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token = Column(String, nullable=False, unique=True)
    platform = Column(String, nullable=True)  # android / ios
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RevokedToken(Base):
    """Refresh tokens invalidated before their natural expiry (logout/revocation)."""

    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String, nullable=False, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
