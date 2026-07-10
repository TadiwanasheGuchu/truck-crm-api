# app/schemas/tracking.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.tracking import PingSource


class PingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    speed_kph: float | None = Field(default=None, ge=0)
    heading: float | None = Field(default=None, ge=0, lt=360)
    recorded_at: datetime
    driver_id: int | None = None


class PingBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    pings: list[PingIn] = Field(min_length=1, max_length=500)


class PingBatchResult(BaseModel):
    accepted: int
    skipped: int


class PingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    truck_id: int
    driver_id: int | None
    trip_segment_id: int | None
    lat: float
    lng: float
    speed_kph: float | None
    heading: float | None
    recorded_at: datetime
    source: PingSource


class PositionInfo(BaseModel):
    lat: float
    lng: float
    recorded_at: datetime


class SegmentEta(BaseModel):
    segment_id: int
    remaining_km: float
    avg_speed_kph: float
    eta: datetime | None
    position: PositionInfo


class TelematicsConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=2, max_length=50)
    api_token: str = Field(min_length=4, max_length=500)
    enabled: bool = True


class TelematicsConfigOut(BaseModel):
    provider: str
    enabled: bool
    last_synced_at: datetime | None
    token_preview: str


class TelematicsSyncResult(BaseModel):
    pings: int
    odometers_updated: int
    duty_logs: int
