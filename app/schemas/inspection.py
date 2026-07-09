# app/schemas/inspection.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.inspection import InspectionType


class InspectionReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    driver_id: int
    trip_segment_id: int | None = None
    type: InspectionType
    checklist: dict | None = None
    defects_found: bool = False
    defects_description: str | None = Field(default=None, max_length=2000)
    safe_to_operate: bool
    # defect found -> open a maintenance item automatically (default on)
    create_maintenance_record: bool = True

    @model_validator(mode="after")
    def defects_need_description(self):
        if self.defects_found and not self.defects_description:
            raise ValueError("defects_description is required when defects_found")
        return self


class InspectionReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int
    driver_id: int
    trip_segment_id: int | None
    type: InspectionType
    checklist: dict | None
    defects_found: bool
    defects_description: str | None
    safe_to_operate: bool
    signed_at: datetime
    created_at: datetime
