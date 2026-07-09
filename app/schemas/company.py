# app/schemas/company.py
from datetime import datetime

from pydantic import BaseModel


class CompanyCreate(BaseModel):
    name: str
    subscription_plan: str = "free"

class CompanyResponse(BaseModel):
    id: int
    name: str
    subscription_plan: str
    created_at: datetime

    model_config = {"from_attributes": True}
