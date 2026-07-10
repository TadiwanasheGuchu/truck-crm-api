# app/schemas/maintenance.py
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.maintenance import MaintenanceStatus, MaintenanceType


class MaintenanceRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    type: MaintenanceType
    description: str = Field(min_length=2, max_length=2000)
    status: MaintenanceStatus = MaintenanceStatus.completed
    odometer_km: float | None = Field(default=None, ge=0)
    cost: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    vendor: str | None = Field(default=None, max_length=200)
    performed_at: datetime | None = None
    invoice_file_id: int | None = None
    # advancing schedule: pass the schedule this work fulfils
    schedule_id: int | None = None


class MaintenanceRecordUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: MaintenanceType | None = None
    description: str | None = Field(default=None, min_length=2, max_length=2000)
    status: MaintenanceStatus | None = None
    odometer_km: float | None = Field(default=None, ge=0)
    cost: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    vendor: str | None = Field(default=None, max_length=200)
    performed_at: datetime | None = None
    invoice_file_id: int | None = None


class MaintenanceRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int
    type: MaintenanceType
    status: MaintenanceStatus
    description: str
    odometer_km: float | None
    cost: Decimal | None
    vendor: str | None
    performed_at: datetime | None
    invoice_file_id: int | None
    created_at: datetime
    updated_at: datetime


class MaintenanceScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    description: str = Field(min_length=2, max_length=500)
    interval_km: float | None = Field(default=None, gt=0)
    interval_days: int | None = Field(default=None, gt=0)
    next_due_odometer_km: float | None = Field(default=None, ge=0)
    next_due_date: date | None = None

    @model_validator(mode="after")
    def at_least_one_interval(self):
        if self.interval_km is None and self.interval_days is None:
            raise ValueError("Provide interval_km, interval_days, or both")
        return self


class MaintenanceScheduleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, min_length=2, max_length=500)
    interval_km: float | None = Field(default=None, gt=0)
    interval_days: int | None = Field(default=None, gt=0)
    next_due_odometer_km: float | None = Field(default=None, ge=0)
    next_due_date: date | None = None


class MaintenanceScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int
    description: str
    interval_km: float | None
    interval_days: int | None
    next_due_odometer_km: float | None
    next_due_date: date | None
    created_at: datetime
    updated_at: datetime


class MaintenanceDueItem(BaseModel):
    schedule: MaintenanceScheduleResponse
    truck_plate: str
    truck_odometer_km: float | None
    due_reason: str  # "date", "odometer" or "date+odometer"
