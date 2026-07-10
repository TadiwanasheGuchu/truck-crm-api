# app/models/compliance.py
import enum

from sqlalchemy import CheckConstraint, Column, Date, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class ComplianceDocType(enum.Enum):
    # truck documents
    registration = "registration"
    insurance = "insurance"
    annual_inspection = "annual_inspection"
    permit = "permit"
    # driver documents
    driving_licence = "driving_licence"
    medical_certificate = "medical_certificate"
    training_certificate = "training_certificate"


TRUCK_DOC_TYPES = {
    ComplianceDocType.registration,
    ComplianceDocType.insurance,
    ComplianceDocType.annual_inspection,
    ComplianceDocType.permit,
}
DRIVER_DOC_TYPES = {
    ComplianceDocType.driving_licence,
    ComplianceDocType.medical_certificate,
    ComplianceDocType.training_certificate,
}

# expired documents of these types block assignment of their truck/driver
CRITICAL_DOC_TYPES = {ComplianceDocType.driving_licence, ComplianceDocType.insurance}


class ComplianceDocument(TimestampMixin, Base):
    """A dated document owned by exactly one truck or one driver."""

    __tablename__ = "compliance_documents"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    truck_id = Column(Integer, ForeignKey("trucks.id"), nullable=True, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    type = Column(Enum(ComplianceDocType), nullable=False, index=True)
    number = Column(String, nullable=True)
    detail = Column(String, nullable=True)  # e.g. licence class
    issued_at = Column(Date, nullable=True)
    expires_at = Column(Date, nullable=False, index=True)
    file_id = Column(Integer, ForeignKey("file_objects.id"), nullable=True)

    truck = relationship("Truck")
    driver = relationship("Driver")

    __table_args__ = (
        CheckConstraint(
            "(truck_id IS NULL) != (driver_id IS NULL)",
            name="ck_compliance_doc_single_owner",
        ),
    )
