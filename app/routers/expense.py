# app/routers/expense.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.models.finance import Expense, ExpenseCategory, FuelPurchase
from app.models.truck import Truck
from app.models.user import User
from app.schemas.common import Page
from app.schemas.finance import (
    ExpenseCreate,
    ExpenseResponse,
    ExpenseUpdate,
    FuelPurchaseCreate,
    FuelPurchaseResponse,
)
from app.services.crud import paginate

router = APIRouter(tags=["Expenses & Fuel"])


# ---------- expenses ----------


@router.post("/expenses/", response_model=ExpenseResponse, status_code=201)
def create_expense(
    payload: ExpenseCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    if payload.paid_by_driver and payload.driver_id is None:
        raise HTTPException(
            status_code=422, detail="paid_by_driver requires driver_id"
        )
    expense = Expense(**payload.model_dump(), company_id=current_user.company_id)
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return expense


@router.get("/expenses/", response_model=Page[ExpenseResponse])
def list_expenses(
    category: ExpenseCategory | None = None,
    truck_id: int | None = None,
    driver_id: int | None = None,
    trip_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Expense)
        .filter(Expense.company_id == current_user.company_id)
        .order_by(Expense.incurred_at.desc())
    )
    if category is not None:
        query = query.filter(Expense.category == category)
    if truck_id is not None:
        query = query.filter(Expense.truck_id == truck_id)
    if driver_id is not None:
        query = query.filter(Expense.driver_id == driver_id)
    if trip_id is not None:
        query = query.filter(Expense.trip_id == trip_id)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


def _get_expense_or_404(expense_id: int, db: Session, user: User) -> Expense:
    expense = (
        db.query(Expense)
        .filter(Expense.id == expense_id, Expense.company_id == user.company_id)
        .first()
    )
    if not expense:
        raise HTTPException(status_code=404, detail="Expense not found")
    return expense


@router.patch("/expenses/{expense_id}", response_model=ExpenseResponse)
def update_expense(
    expense_id: int,
    payload: ExpenseUpdate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    expense = _get_expense_or_404(expense_id, db, current_user)
    if expense.settlement_id is not None:
        raise HTTPException(
            status_code=409, detail="Expense is on a settlement and cannot change"
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(expense, field, value)
    db.commit()
    db.refresh(expense)
    return expense


@router.delete("/expenses/{expense_id}", status_code=204)
def delete_expense(
    expense_id: int,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    expense = _get_expense_or_404(expense_id, db, current_user)
    if expense.settlement_id is not None:
        raise HTTPException(
            status_code=409, detail="Expense is on a settlement and cannot be deleted"
        )
    db.delete(expense)
    db.commit()


# ---------- fuel purchases ----------


@router.post("/fuel-purchases/", response_model=FuelPurchaseResponse, status_code=201)
def create_fuel_purchase(
    payload: FuelPurchaseCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    truck = (
        db.query(Truck)
        .filter(
            Truck.id == payload.truck_id,
            Truck.company_id == current_user.company_id,
            Truck.deleted_at.is_(None),
        )
        .first()
    )
    if not truck:
        raise HTTPException(status_code=404, detail="Truck not found")
    purchase = FuelPurchase(**payload.model_dump(), company_id=current_user.company_id)
    db.add(purchase)
    # a fill-up with a higher odometer reading advances the truck's odometer
    if payload.odometer_km is not None and (
        truck.current_odometer_km is None
        or payload.odometer_km > truck.current_odometer_km
    ):
        truck.current_odometer_km = payload.odometer_km
    db.commit()
    db.refresh(purchase)
    return purchase


@router.get("/fuel-purchases/", response_model=Page[FuelPurchaseResponse])
def list_fuel_purchases(
    truck_id: int | None = None,
    jurisdiction: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    query = (
        db.query(FuelPurchase)
        .filter(FuelPurchase.company_id == current_user.company_id)
        .order_by(FuelPurchase.purchased_at.desc())
    )
    if truck_id is not None:
        query = query.filter(FuelPurchase.truck_id == truck_id)
    if jurisdiction is not None:
        query = query.filter(FuelPurchase.jurisdiction.ilike(jurisdiction))
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
