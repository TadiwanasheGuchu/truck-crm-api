# app/schemas/driver.py

from pydantic import BaseModel

from app.models.driver import DriverStatus


class DriverCreate(BaseModel):
    company_id: int
    full_name: str
    license_number: str
    phone: str | None = None
    status: DriverStatus = DriverStatus.available


class DriverResponse(BaseModel):
    id: int
    company_id: int
    full_name: str
    license_number: str
    phone: str | None
    status: DriverStatus

    model_config = {"from_attributes": True}
