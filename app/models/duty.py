# app/models/duty.py
import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class DutyStatus(enum.Enum):
    driving = "driving"
    on_duty = "on_duty"
    off_duty = "off_duty"
    sleeper = "sleeper"


class DutyLog(TimestampMixin, Base):
    """Manually entered hours-of-service log; ELD sync replaces this in Phase 8."""

    __tablename__ = "duty_logs"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    status = Column(Enum(DutyStatus), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False)
    # NULL = the driver is currently in this status (quick-switch open log)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    # manual entry vs synced from a telematics/ELD provider
    source = Column(String, nullable=False, default="manual", server_default="manual")

    driver = relationship("Driver")
