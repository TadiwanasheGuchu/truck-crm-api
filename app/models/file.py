# app/models/file.py
import enum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class FileObject(Base):
    """An uploaded file; bytes live behind the storage abstraction."""

    __tablename__ = "file_objects"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    size = Column(Integer, nullable=False)
    storage_key = Column(String, nullable=False, unique=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TripDocumentType(enum.Enum):
    bol = "bol"
    pod = "pod"
    rate_confirmation = "rate_confirmation"
    other = "other"


class TripDocument(Base):
    """A file attached to a trip (optionally to one of its segments)."""

    __tablename__ = "trip_documents"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False, index=True)
    segment_id = Column(Integer, ForeignKey("trip_segments.id"), nullable=True)
    file_id = Column(Integer, ForeignKey("file_objects.id"), nullable=False)
    type = Column(Enum(TripDocumentType), nullable=False)
    # proof-of-delivery: who signed for the freight
    received_by = Column(String, nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    file = relationship("FileObject")
    trip = relationship("Trip")
