# app/models/audit.py
from sqlalchemy import JSON, Column, DateTime, Integer, String
from sqlalchemy.sql import func

from app.core.database import Base


class AuditLog(Base):
    """Who changed what: one row per mutated entity per flush.

    Written automatically by the session listeners in app/services/audit.py —
    application code never inserts here directly."""

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    company_id = Column(Integer, nullable=True, index=True)
    action = Column(String, nullable=False)  # insert / update / delete
    entity_type = Column(String, nullable=False, index=True)
    entity_id = Column(Integer, nullable=True)
    # update: {"field": [old, new]}; insert/delete: {"field": value} snapshot
    changes = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
