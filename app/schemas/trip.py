# app/schemas/trip.py
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.trip import (
    CargoType,
    RateType,
    SegmentStatus,
    TripEventType,
    TripStatus,
)


class TripCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: int
    cargo_description: str | None = Field(default=None, max_length=500)
    cargo_weight_kg: float | None = Field(default=None, gt=0)
    cargo_type: CargoType = CargoType.general
    special_instructions: str | None = Field(default=None, max_length=2000)
    bol_number: str | None = Field(default=None, max_length=100)
    po_number: str | None = Field(default=None, max_length=100)
    rate_confirmation_number: str | None = Field(default=None, max_length=100)
    rate_amount: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    rate_type: RateType = RateType.flat
    fuel_surcharge: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class TripUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: int | None = None
    cargo_description: str | None = Field(default=None, max_length=500)
    cargo_weight_kg: float | None = Field(default=None, gt=0)
    cargo_type: CargoType | None = None
    special_instructions: str | None = Field(default=None, max_length=2000)
    bol_number: str | None = Field(default=None, max_length=100)
    po_number: str | None = Field(default=None, max_length=100)
    rate_confirmation_number: str | None = Field(default=None, max_length=100)
    rate_amount: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    rate_type: RateType | None = None
    fuel_surcharge: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class TripResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    client_id: int
    reference_number: str
    overall_status: TripStatus
    cargo_description: str | None
    cargo_weight_kg: float | None
    cargo_type: CargoType
    special_instructions: str | None
    bol_number: str | None
    po_number: str | None
    rate_confirmation_number: str | None
    rate_amount: Decimal | None
    rate_type: RateType
    fuel_surcharge: Decimal | None
    currency: str
    invoice_id: int | None
    # route summary (computed) — additive fields for list views
    origin: str | None
    destination: str | None
    segment_count: int
    total_distance_km: float | None
    client_name: str | None
    created_at: datetime
    updated_at: datetime


class TripStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TripStatus


class TripSegmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: int
    truck_id: int | None = None
    driver_id: int | None = None
    origin: str = Field(min_length=2, max_length=200)
    destination: str = Field(min_length=2, max_length=200)
    sequence_order: int = Field(ge=1)
    distance_km: float | None = Field(default=None, gt=0)
    jurisdiction: str | None = Field(default=None, min_length=2, max_length=100)
    origin_lat: float | None = Field(default=None, ge=-90, le=90)
    origin_lng: float | None = Field(default=None, ge=-180, le=180)
    destination_lat: float | None = Field(default=None, ge=-90, le=90)
    destination_lng: float | None = Field(default=None, ge=-180, le=180)
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    pickup_window_start: datetime | None = None
    pickup_window_end: datetime | None = None
    delivery_window_start: datetime | None = None
    delivery_window_end: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def truck_and_driver_together(self):
        if (self.truck_id is None) != (self.driver_id is None):
            raise ValueError("truck_id and driver_id must be provided together")
        return self


class TripSegmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str | None = Field(default=None, min_length=2, max_length=200)
    destination: str | None = Field(default=None, min_length=2, max_length=200)
    sequence_order: int | None = Field(default=None, ge=1)
    distance_km: float | None = Field(default=None, gt=0)
    jurisdiction: str | None = Field(default=None, min_length=2, max_length=100)
    origin_lat: float | None = Field(default=None, ge=-90, le=90)
    origin_lng: float | None = Field(default=None, ge=-180, le=180)
    destination_lat: float | None = Field(default=None, ge=-90, le=90)
    destination_lng: float | None = Field(default=None, ge=-180, le=180)
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    pickup_window_start: datetime | None = None
    pickup_window_end: datetime | None = None
    delivery_window_start: datetime | None = None
    delivery_window_end: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)


class TripSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    truck_id: int | None
    driver_id: int | None
    origin: str
    destination: str
    sequence_order: int
    distance_km: float | None
    jurisdiction: str | None
    origin_lat: float | None
    origin_lng: float | None
    destination_lat: float | None
    destination_lng: float | None
    departure_time: datetime | None
    arrival_time: datetime | None
    pickup_window_start: datetime | None
    pickup_window_end: datetime | None
    delivery_window_start: datetime | None
    delivery_window_end: datetime | None
    notes: str | None
    status: SegmentStatus
    created_at: datetime
    updated_at: datetime


class SegmentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SegmentStatus


class SegmentAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    driver_id: int
    # admins only: assign despite expired critical compliance documents
    override_compliance: bool = False


class CheckCallCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=2000)
    location: str | None = Field(default=None, max_length=200)


class TripEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    segment_id: int | None
    user_id: int | None
    event_type: TripEventType
    old_value: str | None
    new_value: str | None
    note: str | None
    created_at: datetime
