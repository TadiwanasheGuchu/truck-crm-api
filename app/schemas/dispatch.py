# app/schemas/dispatch.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.trip import SegmentStatus
from app.schemas.driver import DriverResponse
from app.schemas.trip import TripResponse, TripSegmentResponse
from app.schemas.truck import TruckResponse


class DispatchBoard(BaseModel):
    planned: list[TripResponse]
    in_progress: list[TripResponse]
    unassigned_segments: list[TripSegmentResponse]
    missing_documents: list[TripResponse]


class FleetTripInfo(BaseModel):
    segment_id: int
    trip_id: int
    trip_reference: str
    origin: str
    destination: str
    status: SegmentStatus
    distance_km: float | None
    cargo_weight_kg: float | None
    driver_name: str | None


class FleetPosition(BaseModel):
    lat: float
    lng: float
    recorded_at: datetime


class FleetStatusItem(BaseModel):
    """One truck's live picture — powers the dashboard fleet strip."""

    truck_id: int
    plate_number: str
    truck_status: str
    capacity_kg: float | None
    trip: FleetTripInfo | None
    position: FleetPosition | None
    eta: datetime | None
    remaining_km: float | None
    maintenance_due: bool
    insurance_days_left: int | None


class AvailableResources(BaseModel):
    window_start: datetime | None
    window_end: datetime | None
    trucks: list[TruckResponse]
    drivers: list[DriverResponse]


class ScheduleItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    trip_reference: str
    origin: str
    destination: str
    sequence_order: int
    status: SegmentStatus
    distance_km: float | None
    departure_time: datetime | None
    arrival_time: datetime | None
    pickup_window_start: datetime | None
    delivery_window_end: datetime | None

    @classmethod
    def from_segment(cls, segment) -> "ScheduleItem":
        return cls(
            id=segment.id,
            trip_id=segment.trip_id,
            trip_reference=segment.trip.reference_number,
            origin=segment.origin,
            destination=segment.destination,
            sequence_order=segment.sequence_order,
            status=segment.status,
            distance_km=segment.distance_km,
            departure_time=segment.departure_time,
            arrival_time=segment.arrival_time,
            pickup_window_start=segment.pickup_window_start,
            delivery_window_end=segment.delivery_window_end,
        )
