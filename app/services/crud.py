# app/services/crud.py
"""Shared query helpers used by the CRUD routers."""
from fastapi import HTTPException
from sqlalchemy import Column
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session


def paginate(query: Query, limit: int, offset: int) -> tuple[list, int]:
    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return items, total


def apply_sort(query: Query, sort_map: dict[str, Column], sort: str, order: str) -> Query:
    column = sort_map.get(sort)
    if column is None:
        allowed = ", ".join(sorted(sort_map))
        raise HTTPException(status_code=422, detail=f"Invalid sort field. Allowed: {allowed}")
    return query.order_by(column.desc() if order == "desc" else column.asc())


def commit_or_conflict(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=message) from None
