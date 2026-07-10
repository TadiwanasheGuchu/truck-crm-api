# app/schemas/driver.py
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.driver import DriverStatus, PayType

PHONE_PATTERN = r"^\+?[0-9 \-()]{5,20}$"


class DriverCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=100)
    license_number: str = Field(min_length=2, max_length=50)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    status: DriverStatus = DriverStatus.available
    pay_type: PayType | None = None
    pay_rate: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    telematics_id: str | None = Field(default=None, max_length=100)


class DriverUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    license_number: str | None = Field(default=None, min_length=2, max_length=50)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    status: DriverStatus | None = None
    pay_type: PayType | None = None
    pay_rate: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    telematics_id: str | None = Field(default=None, max_length=100)


class DriverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    full_name: str
    license_number: str
    phone: str | None
    status: DriverStatus
    pay_type: PayType | None
    pay_rate: Decimal | None
    telematics_id: str | None
    created_at: datetime
    updated_at: datetime
