# app/schemas/compliance.py
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.compliance import ComplianceDocType


class ComplianceDocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int | None = None
    driver_id: int | None = None
    type: ComplianceDocType
    number: str | None = Field(default=None, max_length=100)
    detail: str | None = Field(default=None, max_length=200)
    issued_at: date | None = None
    expires_at: date
    file_id: int | None = None

    @model_validator(mode="after")
    def exactly_one_owner(self):
        if (self.truck_id is None) == (self.driver_id is None):
            raise ValueError("Provide exactly one of truck_id or driver_id")
        return self


class ComplianceDocumentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str | None = Field(default=None, max_length=100)
    detail: str | None = Field(default=None, max_length=200)
    issued_at: date | None = None
    expires_at: date | None = None
    file_id: int | None = None


class ComplianceDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int | None
    driver_id: int | None
    type: ComplianceDocType
    number: str | None
    detail: str | None
    issued_at: date | None
    expires_at: date
    file_id: int | None
    created_at: datetime
    updated_at: datetime


class ExpiringDocument(BaseModel):
    document: ComplianceDocumentResponse
    days_until_expiry: int
    owner_label: str  # e.g. "truck ABC123" or "driver John Moyo"
