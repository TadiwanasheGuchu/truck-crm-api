# app/schemas/trip.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.trip import SegmentStatus, TripStatus


class TripCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: int


class TripUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: int | None = None
    # NOTE: free-form status editing is temporary; Phase 4 replaces it with
    # a dedicated transition endpoint that validates the lifecycle.
    overall_status: TripStatus | None = None


class TripResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    client_id: int
    overall_status: TripStatus
    created_at: datetime
    updated_at: datetime


class TripSegmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: int
    truck_id: int
    driver_id: int
    origin: str = Field(min_length=2, max_length=200)
    destination: str = Field(min_length=2, max_length=200)
    sequence_order: int = Field(ge=1)
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    status: SegmentStatus = SegmentStatus.pending


class TripSegmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int | None = None
    driver_id: int | None = None
    origin: str | None = Field(default=None, min_length=2, max_length=200)
    destination: str | None = Field(default=None, min_length=2, max_length=200)
    sequence_order: int | None = Field(default=None, ge=1)
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    status: SegmentStatus | None = None


class TripSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    truck_id: int
    driver_id: int
    origin: str
    destination: str
    sequence_order: int
    departure_time: datetime | None
    arrival_time: datetime | None
    status: SegmentStatus
    created_at: datetime
    updated_at: datetime
