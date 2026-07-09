# app/schemas/incident.py
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.incident import IncidentSeverity, IncidentType


class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    driver_id: int | None = None
    trip_id: int | None = None
    type: IncidentType
    severity: IncidentSeverity
    occurred_at: datetime
    description: str = Field(min_length=2, max_length=5000)
    cost_estimate: Decimal | None = Field(default=None, ge=0, decimal_places=2)


class IncidentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: IncidentType | None = None
    severity: IncidentSeverity | None = None
    occurred_at: datetime | None = None
    description: str | None = Field(default=None, min_length=2, max_length=5000)
    cost_estimate: Decimal | None = Field(default=None, ge=0, decimal_places=2)


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int
    driver_id: int | None
    trip_id: int | None
    type: IncidentType
    severity: IncidentSeverity
    occurred_at: datetime
    description: str
    cost_estimate: Decimal | None
    created_at: datetime
    updated_at: datetime
