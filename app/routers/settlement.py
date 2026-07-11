# app/routers/settlement.py
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.driver import Driver
from app.models.finance import Expense, Settlement, SettlementLine, SettlementStatus
from app.models.user import User, UserRole
from app.schemas.common import Page
from app.schemas.finance import (
    SettlementLineCreate,
    SettlementResponse,
    SettlementStatusUpdate,
)
from app.services import billing
from app.services.crud import paginate

router = APIRouter(prefix="/settlements", tags=["Settlements"])

STATUS_TRANSITIONS = {
    SettlementStatus.draft: {SettlementStatus.approved},
    SettlementStatus.approved: {SettlementStatus.paid},
    SettlementStatus.paid: set(),
}


def _get_or_404(settlement_id: int, db: Session, user: User) -> Settlement:
    settlement = (
        db.query(Settlement)
        .filter(
            Settlement.id == settlement_id,
            Settlement.company_id == user.company_id,
        )
        .first()
    )
    if not settlement:
        raise HTTPException(status_code=404, detail="Settlement not found")
    if user.role == UserRole.driver and settlement.driver_id != user.driver_id:
        raise HTTPException(status_code=404, detail="Settlement not found")
    return settlement


@router.post("/generate", response_model=SettlementResponse, status_code=201)
def generate_settlement(
    driver_id: int,
    period_start: date,
    period_end: date,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Compute a draft settlement for the period. Idempotent: a segment or
    expense that already sits on a settlement is never picked up again."""
    if period_end < period_start:
        raise HTTPException(status_code=422, detail="period_end before period_start")
    driver = (
        db.query(Driver)
        .filter(
            Driver.id == driver_id,
            Driver.company_id == current_user.company_id,
            Driver.deleted_at.is_(None),
        )
        .first()
    )
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")

    settlement = Settlement(
        company_id=current_user.company_id,
        driver_id=driver.id,
        period_start=period_start,
        period_end=period_end,
    )
    earning_lines = billing.build_earning_lines(
        db, driver, settlement, period_start, period_end
    )
    reimbursement_pairs = billing.build_reimbursement_lines(
        db, driver, period_start, period_end
    )
    if not earning_lines and not reimbursement_pairs:
        raise HTTPException(
            status_code=409, detail="Nothing to settle for this driver and period"
        )

    db.add(settlement)
    db.flush()
    for line in earning_lines:
        line.settlement_id = settlement.id
        db.add(line)
    for line, expense in reimbursement_pairs:
        line.settlement_id = settlement.id
        db.add(line)
        expense.settlement_id = settlement.id
    db.flush()
    db.refresh(settlement)
    billing.recompute_settlement_totals(settlement)
    db.commit()
    db.refresh(settlement)
    return settlement


@router.get("/", response_model=Page[SettlementResponse])
def list_settlements(
    driver_id: int | None = None,
    status: SettlementStatus | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Settlement)
        .options(selectinload(Settlement.lines))
        .filter(Settlement.company_id == current_user.company_id)
        .order_by(Settlement.created_at.desc())
    )
    if current_user.role == UserRole.driver:
        # drivers see their own settlements and nothing financial beyond that
        query = query.filter(Settlement.driver_id == current_user.driver_id)
    elif driver_id is not None:
        query = query.filter(Settlement.driver_id == driver_id)
    if status is not None:
        query = query.filter(Settlement.status == status)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{settlement_id}", response_model=SettlementResponse)
def get_settlement(
    settlement_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_404(settlement_id, db, current_user)


@router.post(
    "/{settlement_id}/lines", response_model=SettlementResponse, status_code=201
)
def add_settlement_line(
    settlement_id: int,
    payload: SettlementLineCreate,
    current_user: User = Depends(require_roles("admin", "dispatcher")),
    db: Session = Depends(get_db),
):
    """Manual line on a draft settlement — deductions (advances, damages) or
    one-off earnings/reimbursements."""
    settlement = _get_or_404(settlement_id, db, current_user)
    if settlement.status != SettlementStatus.draft:
        raise HTTPException(
            status_code=409, detail="Lines can only be added to draft settlements"
        )
    db.add(SettlementLine(**payload.model_dump(), settlement_id=settlement.id))
    db.flush()
    db.refresh(settlement)
    billing.recompute_settlement_totals(settlement)
    db.commit()
    db.refresh(settlement)
    return settlement


@router.patch("/{settlement_id}/status", response_model=SettlementResponse)
def change_settlement_status(
    settlement_id: int,
    payload: SettlementStatusUpdate,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    settlement = _get_or_404(settlement_id, db, current_user)
    allowed = STATUS_TRANSITIONS[settlement.status]
    if payload.status not in allowed:
        allowed_names = ", ".join(sorted(s.value for s in allowed)) or "none"
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot change status from '{settlement.status.value}' to "
                f"'{payload.status.value}'. Allowed next states: {allowed_names}"
            ),
        )
    settlement.status = payload.status
    db.commit()
    db.refresh(settlement)
    return settlement


@router.delete("/{settlement_id}", status_code=204)
def delete_settlement(
    settlement_id: int,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Deleting a draft frees its segments and expenses for a future run."""
    settlement = _get_or_404(settlement_id, db, current_user)
    if settlement.status != SettlementStatus.draft:
        raise HTTPException(
            status_code=409, detail="Only draft settlements can be deleted"
        )
    db.query(Expense).filter(Expense.settlement_id == settlement.id).update(
        {"settlement_id": None}
    )
    db.delete(settlement)
    db.commit()
