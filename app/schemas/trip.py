# app/schemas/trip.py
from datetime import datetime

from pydantic import BaseModel

from app.models.trip import SegmentStatus, TripStatus


class TripCreate(BaseModel):
    company_id: int
    client_id: int


class TripResponse(BaseModel):
    id: int
    company_id: int
    client_id: int
    overall_status: TripStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class TripSegmentCreate(BaseModel):
    trip_id: int
    truck_id: int
    driver_id: int
    origin: str
    destination: str
    sequence_order: int
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    status: SegmentStatus = SegmentStatus.pending


class TripSegmentResponse(BaseModel):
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

    model_config = {"from_attributes": True}
