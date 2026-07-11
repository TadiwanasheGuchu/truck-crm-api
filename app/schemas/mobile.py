# app/schemas/mobile.py
"""Request/response shapes for the driver mobile API."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.duty import DutyStatus
from app.models.finance import ExpenseCategory
from app.models.trip import SegmentStatus


class DriverTripItem(BaseModel):
    segment_id: int
    trip_id: int
    trip_reference: str
    status: SegmentStatus
    origin: str
    destination: str
    distance_km: float | None
    pickup_window_start: datetime | None
    pickup_window_end: datetime | None
    delivery_window_start: datetime | None
    delivery_window_end: datetime | None
    cargo_description: str | None
    special_instructions: str | None
    client_name: str | None
    client_phone: str | None


class DriverSegmentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SegmentStatus
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class DriverPodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: int
    received_by: str = Field(min_length=2, max_length=200)


class DriverExpenseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ExpenseCategory
    amount: Decimal = Field(gt=0, decimal_places=2)
    description: str | None = Field(default=None, max_length=500)
    trip_id: int | None = None
    incurred_at: datetime
    receipt_file_id: int | None = None


class DutySwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: DutyStatus


class DutyStatusResponse(BaseModel):
    status: DutyStatus
    since: datetime | None


class DeviceTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=8, max_length=500)
    platform: str | None = Field(default=None, max_length=20)
