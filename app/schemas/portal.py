# app/schemas/portal.py
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.billing import InvoiceStatus
from app.models.file import TripDocumentType
from app.models.portal import QuoteStatus
from app.models.trip import TripStatus


class ApproxPosition(BaseModel):
    lat: float
    lng: float
    recorded_at: datetime


class ShipmentSummary(BaseModel):
    id: int
    reference_number: str
    status: TripStatus
    cargo_description: str | None
    origin: str | None
    destination: str | None
    created_at: datetime
    approx_position: ApproxPosition | None
    eta: datetime | None


class TrackingEvent(BaseModel):
    at: datetime
    label: str


class TrackingTimeline(BaseModel):
    reference_number: str
    status: TripStatus
    origin: str | None
    destination: str | None
    events: list[TrackingEvent]


class ShareLinkResponse(BaseModel):
    token: str
    url_path: str
    expires_at: datetime


class PortalInvoice(BaseModel):
    id: int
    invoice_number: str
    status: InvoiceStatus
    total: Decimal
    balance: Decimal
    currency: str
    issued_at: datetime | None
    due_at: datetime | None


class PortalDocument(BaseModel):
    id: int
    trip_id: int
    trip_reference: str
    type: TripDocumentType
    received_by: str | None
    created_at: datetime
    file_id: int


class QuoteRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str = Field(min_length=2, max_length=200)
    destination: str = Field(min_length=2, max_length=200)
    cargo_description: str | None = Field(default=None, max_length=500)
    cargo_weight_kg: float | None = Field(default=None, gt=0)
    requested_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)


class QuoteRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    origin: str
    destination: str
    cargo_description: str | None
    cargo_weight_kg: float | None
    requested_date: date | None
    notes: str | None
    status: QuoteStatus
    quoted_amount: Decimal | None
    trip_id: int | None
    created_at: datetime


class QuoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: QuoteStatus | None = None
    quoted_amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)
