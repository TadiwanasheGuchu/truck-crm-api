# app/schemas/truck.py
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.truck import TruckStatus


class TruckCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plate_number: str = Field(min_length=2, max_length=20)
    vin: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=100)
    manufacturer: str | None = Field(default=None, max_length=100)
    year: int | None = Field(default=None, ge=1950, le=2100)
    status: TruckStatus = TruckStatus.active
    current_odometer_km: float | None = Field(default=None, ge=0)
    capacity_kg: float | None = Field(default=None, gt=0)
    last_service_date: date | None = None
    telematics_id: str | None = Field(default=None, max_length=100)


class TruckUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plate_number: str | None = Field(default=None, min_length=2, max_length=20)
    vin: str | None = Field(default=None, max_length=32)
    model: str | None = Field(default=None, max_length=100)
    manufacturer: str | None = Field(default=None, max_length=100)
    year: int | None = Field(default=None, ge=1950, le=2100)
    status: TruckStatus | None = None
    current_odometer_km: float | None = Field(default=None, ge=0)
    capacity_kg: float | None = Field(default=None, gt=0)
    last_service_date: date | None = None
    telematics_id: str | None = Field(default=None, max_length=100)


class TruckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    plate_number: str
    vin: str | None
    model: str | None
    manufacturer: str | None
    year: int | None
    status: TruckStatus
    current_odometer_km: float | None
    capacity_kg: float | None
    last_service_date: date | None
    telematics_id: str | None
    created_at: datetime
    updated_at: datetime
