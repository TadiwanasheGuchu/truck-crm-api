# app/schemas/company.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CompanyCreate(BaseModel):
    name: str
    subscription_plan: str = "free"


class CompanyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    hos_daily_driving_limit_hours: float | None = Field(default=None, gt=0, le=24)
    hos_weekly_driving_limit_hours: float | None = Field(default=None, gt=0, le=168)
    require_pod_for_invoicing: bool | None = None


class CompanyResponse(BaseModel):
    id: int
    name: str
    subscription_plan: str
    hos_daily_driving_limit_hours: float
    hos_weekly_driving_limit_hours: float
    require_pod_for_invoicing: bool
    created_at: datetime

    model_config = {"from_attributes": True}
