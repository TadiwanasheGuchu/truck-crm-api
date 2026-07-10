# app/schemas/finance.py
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.finance import (
    ExpenseCategory,
    SettlementLineType,
    SettlementStatus,
)


class ExpenseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ExpenseCategory
    amount: Decimal = Field(gt=0, decimal_places=2)
    description: str | None = Field(default=None, max_length=500)
    truck_id: int | None = None
    driver_id: int | None = None
    trip_id: int | None = None
    incurred_at: datetime
    paid_by_driver: bool = False
    receipt_file_id: int | None = None


class ExpenseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ExpenseCategory | None = None
    amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)
    description: str | None = Field(default=None, max_length=500)
    truck_id: int | None = None
    driver_id: int | None = None
    trip_id: int | None = None
    incurred_at: datetime | None = None
    paid_by_driver: bool | None = None
    receipt_file_id: int | None = None


class ExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    category: ExpenseCategory
    amount: Decimal
    description: str | None
    truck_id: int | None
    driver_id: int | None
    trip_id: int | None
    incurred_at: datetime
    paid_by_driver: bool
    settlement_id: int | None
    receipt_file_id: int | None
    created_at: datetime
    updated_at: datetime


class FuelPurchaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    truck_id: int
    driver_id: int | None = None
    litres: float = Field(gt=0)
    amount: Decimal = Field(gt=0, decimal_places=2)
    odometer_km: float | None = Field(default=None, ge=0)
    jurisdiction: str = Field(min_length=2, max_length=100)
    purchased_at: datetime
    vendor: str | None = Field(default=None, max_length=200)


class FuelPurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    truck_id: int
    driver_id: int | None
    litres: float
    amount: Decimal
    odometer_km: float | None
    jurisdiction: str
    purchased_at: datetime
    vendor: str | None
    created_at: datetime


class FuelTaxJurisdiction(BaseModel):
    jurisdiction: str
    litres: float
    fuel_cost: Decimal
    distance_km: float


class FuelTaxReport(BaseModel):
    quarter: str
    period_start: datetime
    period_end: datetime
    jurisdictions: list[FuelTaxJurisdiction]
    total_litres: float
    total_distance_km: float


class FuelEfficiencyReport(BaseModel):
    truck_id: int
    purchases_counted: int
    distance_km: float | None
    litres: float | None
    litres_per_100km: float | None
    cost_per_km: Decimal | None


class SettlementLineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: SettlementLineType = SettlementLineType.deduction
    description: str = Field(min_length=2, max_length=500)
    amount: Decimal = Field(gt=0, decimal_places=2)


class SettlementLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: SettlementLineType
    trip_segment_id: int | None
    expense_id: int | None
    description: str
    amount: Decimal


class SettlementStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SettlementStatus


class SettlementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    driver_id: int
    period_start: date
    period_end: date
    status: SettlementStatus
    gross_pay: Decimal
    reimbursements_total: Decimal
    deductions_total: Decimal
    net_pay: Decimal
    lines: list[SettlementLineResponse]
    created_at: datetime
    updated_at: datetime
