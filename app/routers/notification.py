# app/routers/notification.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.models.notification import JobRun, Notification, NotificationPreference
from app.models.user import User
from app.schemas.common import Page
from app.schemas.notification import (
    JobRunResponse,
    NotificationResponse,
    PreferenceResponse,
    PreferenceUpdate,
)
from app.services.crud import paginate
from app.services.jobs import JOBS, run_job

router = APIRouter(tags=["Notifications"])


@router.get("/notifications/", response_model=Page[NotificationResponse])
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Notification)
        .filter(
            Notification.company_id == current_user.company_id,
            Notification.user_id == current_user.id,
        )
        .order_by(Notification.created_at.desc(), Notification.id.desc())
    )
    if unread_only:
        query = query.filter(Notification.read_at.is_(None))
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("/notifications/{notification_id}/read", response_model=NotificationResponse)
def mark_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notification = (
        db.query(Notification)
        .filter(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
        .first()
    )
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notification.read_at is None:
        notification.read_at = func.now()
        db.commit()
    db.refresh(notification)
    return notification


@router.post("/notifications/read-all", status_code=204)
def mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(Notification).filter(
        Notification.user_id == current_user.id,
        Notification.read_at.is_(None),
    ).update({"read_at": func.now()})
    db.commit()


@router.get("/notifications/preferences", response_model=list[PreferenceResponse])
def list_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(NotificationPreference)
        .filter(NotificationPreference.user_id == current_user.id)
        .all()
    )


@router.put("/notifications/preferences", response_model=PreferenceResponse)
def set_preference(
    payload: PreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = (
        db.query(NotificationPreference)
        .filter(
            NotificationPreference.user_id == current_user.id,
            NotificationPreference.event == payload.event,
        )
        .first()
    )
    if pref is None:
        pref = NotificationPreference(user_id=current_user.id, event=payload.event)
        db.add(pref)
    pref.in_app = payload.in_app
    pref.email = payload.email
    pref.sms = payload.sms
    db.commit()
    db.refresh(pref)
    return pref


# ---------- background jobs ----------


@router.post("/jobs/{job_name}/run", response_model=JobRunResponse)
def trigger_job(
    job_name: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if job_name not in JOBS:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown job. Available: {', '.join(sorted(JOBS))}",
        )
    return run_job(db, job_name)


@router.get("/jobs/runs", response_model=Page[JobRunResponse])
def list_job_runs(
    job_name: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    query = db.query(JobRun).order_by(JobRun.ran_at.desc(), JobRun.id.desc())
    if job_name is not None:
        query = query.filter(JobRun.job_name == job_name)
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
