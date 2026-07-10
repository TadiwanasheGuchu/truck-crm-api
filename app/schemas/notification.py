# app/schemas/notification.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.notification import NotificationEvent


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event: NotificationEvent
    title: str
    body: str
    entity_type: str | None
    entity_id: int | None
    emailed: bool
    read_at: datetime | None
    created_at: datetime


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: NotificationEvent
    in_app: bool = True
    email: bool = True
    sms: bool = False


class PreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: NotificationEvent
    in_app: bool
    email: bool
    sms: bool


class JobRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_name: str
    status: str
    detail: str | None
    error: str | None
    ran_at: datetime
