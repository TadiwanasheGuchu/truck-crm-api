# app/schemas/duty.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.duty import DutyStatus


class DutyLogCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    driver_id: int
    status: DutyStatus
    started_at: datetime
    ended_at: datetime

    @model_validator(mode="after")
    def end_after_start(self):
        if self.ended_at <= self.started_at:
            raise ValueError("ended_at must be after started_at")
        return self


class DutyLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    driver_id: int
    status: DutyStatus
    started_at: datetime
    ended_at: datetime | None
    source: str
    created_at: datetime


class DriverHoursSummary(BaseModel):
    driver_id: int
    period: str
    hours: dict[str, float]  # per duty status
    daily_driving_limit_hours: float
    weekly_driving_limit_hours: float
    warnings: list[str]
