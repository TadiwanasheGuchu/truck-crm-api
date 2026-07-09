# app/schemas/driver.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.driver import DriverStatus

PHONE_PATTERN = r"^\+?[0-9 \-()]{5,20}$"


class DriverCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=100)
    license_number: str = Field(min_length=2, max_length=50)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    status: DriverStatus = DriverStatus.available


class DriverUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    license_number: str | None = Field(default=None, min_length=2, max_length=50)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    status: DriverStatus | None = None


class DriverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    full_name: str
    license_number: str
    phone: str | None
    status: DriverStatus
    created_at: datetime
    updated_at: datetime
