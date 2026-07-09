# app/schemas/truck.py
from datetime import date

from pydantic import BaseModel

from app.models.truck import TruckStatus


class TruckCreate(BaseModel):
    company_id: int
    plate_number: str
    vin: str | None = None
    model: str | None = None
    manufacturer: str | None = None
    year: int | None = None
    status: TruckStatus = TruckStatus.active
    mileage: float | None = None
    last_service_date: date | None = None


class TruckResponse(BaseModel):
    id: int
    company_id: int
    plate_number: str
    vin: str | None
    model: str | None
    manufacturer: str | None
    year: int | None
    status: TruckStatus
    mileage: float | None
    last_service_date: date | None

    model_config = {"from_attributes": True}
