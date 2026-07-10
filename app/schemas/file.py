# app/schemas/file.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.file import TripDocumentType


class FileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    filename: str
    content_type: str
    size: int
    uploaded_by: int
    created_at: datetime


class TripDocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: int
    type: TripDocumentType
    segment_id: int | None = None
    received_by: str | None = Field(default=None, max_length=200)


class TripDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    segment_id: int | None
    file_id: int
    type: TripDocumentType
    received_by: str | None
    uploaded_by: int
    created_at: datetime
    file: FileResponse
