# app/schemas/billing.py
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.billing import ChargeType, InvoiceStatus
from app.models.trip import RateType


class AccessorialChargeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ChargeType
    description: str | None = Field(default=None, max_length=500)
    amount: Decimal = Field(gt=0, decimal_places=2)


class AccessorialChargeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    type: ChargeType
    description: str | None
    amount: Decimal
    created_at: datetime


class ClientRateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str | None = Field(default=None, min_length=2, max_length=200)
    destination: str | None = Field(default=None, min_length=2, max_length=200)
    rate_type: RateType = RateType.flat
    rate_amount: Decimal = Field(gt=0, decimal_places=2)


class ClientRateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    origin: str | None
    destination: str | None
    rate_type: RateType
    rate_amount: Decimal
    created_at: datetime


class InvoiceFromTripsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_ids: list[int] = Field(min_length=1)
    tax_rate_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    notes: str | None = Field(default=None, max_length=2000)


class InvoiceLineItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int | None
    description: str
    amount: Decimal


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=0, decimal_places=2)
    received_at: datetime
    method: str | None = Field(default=None, max_length=50)
    reference: str | None = Field(default=None, max_length=100)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    amount: Decimal
    received_at: datetime
    method: str | None
    reference: str | None


class InvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    client_id: int
    invoice_number: str
    status: InvoiceStatus
    subtotal: Decimal
    tax_amount: Decimal
    total: Decimal
    currency: str
    issued_at: datetime | None
    due_at: datetime | None
    notes: str | None
    line_items: list[InvoiceLineItemResponse]
    payments: list[PaymentResponse]
    created_at: datetime
    updated_at: datetime


class AgingBucket(BaseModel):
    label: str
    invoice_count: int
    outstanding: Decimal


class AgingReport(BaseModel):
    as_of: datetime
    buckets: list[AgingBucket]
    total_outstanding: Decimal


class TripProfitability(BaseModel):
    trip_id: int
    reference_number: str
    currency: str
    revenue: Decimal
    base_revenue: Decimal
    fuel_surcharge: Decimal
    accessorials: Decimal
    expenses: Decimal
    driver_pay: Decimal
    margin: Decimal
    margin_percent: float | None
    distance_km: float
    revenue_per_km: Decimal | None
