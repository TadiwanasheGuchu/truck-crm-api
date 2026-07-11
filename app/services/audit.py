# app/services/audit.py
"""Automatic audit trail: session listeners diff every business-model mutation.

The actor comes from a request-scoped contextvar set during authentication.
Diffs are collected in before_flush (attribute history is still live there);
insert ids only exist after the flush, so rows are written in after_flush on
the flush's own connection — same transaction, atomic with the change itself.
"""
import datetime as dt
from contextvars import ContextVar
from decimal import Decimal
from enum import Enum

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.models.audit import AuditLog

current_user_id: ContextVar[int | None] = ContextVar("current_user_id", default=None)
current_company_id: ContextVar[int | None] = ContextVar(
    "current_company_id", default=None
)

# noise / meta tables that are audit trails themselves or high-volume telemetry
SKIP_TABLES = {
    "audit_log",
    "trip_events",
    "notifications",
    "job_runs",
    "location_pings",
    "revoked_tokens",
    "device_tokens",
}
# never record secrets
SKIP_FIELDS = {"password_hash", "api_token_encrypted"}

_PENDING_KEY = "pending_audit_rows"
_NEW_OBJECTS_KEY = "pending_audit_inserts"


def _jsonable(value):
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict | list):
        return value
    # SQL expressions (e.g. func.now() on soft deletes) and other exotics
    return str(value)


def _snapshot(obj) -> dict:
    data = {}
    for attr in inspect(obj).mapper.column_attrs:
        if attr.key in SKIP_FIELDS:
            continue
        value = getattr(obj, attr.key)
        if value is not None:
            data[attr.key] = _jsonable(value)
    return data


def _update_diff(obj) -> dict:
    diff = {}
    for attr in inspect(obj).mapper.column_attrs:
        if attr.key in SKIP_FIELDS:
            continue
        history = inspect(obj).attrs[attr.key].history
        if not history.has_changes():
            continue
        old = history.deleted[0] if history.deleted else None
        new = history.added[0] if history.added else None
        diff[attr.key] = [_jsonable(old), _jsonable(new)]
    return diff


def _base_row(obj, action: str) -> dict:
    return {
        "user_id": current_user_id.get(),
        "company_id": getattr(obj, "company_id", None) or current_company_id.get(),
        "action": action,
        "entity_type": obj.__tablename__,
        "entity_id": getattr(obj, "id", None),
    }


def _auditable(obj) -> bool:
    return (
        hasattr(obj, "__tablename__")
        and obj.__tablename__ not in SKIP_TABLES
        and not isinstance(obj, AuditLog)
    )


@event.listens_for(Session, "before_flush")
def _collect_changes(session, flush_context, instances):
    rows = session.info.setdefault(_PENDING_KEY, [])
    for obj in session.dirty:
        if not _auditable(obj) or not session.is_modified(obj):
            continue
        diff = _update_diff(obj)
        if diff:
            rows.append({**_base_row(obj, "update"), "changes": diff})
    for obj in session.deleted:
        if _auditable(obj):
            rows.append({**_base_row(obj, "delete"), "changes": _snapshot(obj)})
    # ids for new objects arrive during the flush — snapshot them afterwards
    session.info.setdefault(_NEW_OBJECTS_KEY, []).extend(
        obj for obj in session.new if _auditable(obj)
    )


@event.listens_for(Session, "after_flush")
def _write_audit_rows(session, flush_context):
    rows = session.info.pop(_PENDING_KEY, [])
    for obj in session.info.pop(_NEW_OBJECTS_KEY, []):
        rows.append({**_base_row(obj, "insert"), "changes": _snapshot(obj)})
    if rows:
        # Core insert on the flush's own connection: atomic with the mutation,
        # and it cannot re-trigger ORM flush events
        session.connection().execute(AuditLog.__table__.insert(), rows)
