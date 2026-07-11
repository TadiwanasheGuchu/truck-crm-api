# app/services/notify.py
"""Notification pipeline: in-app rows always, email/SMS behind channel gates.

Without SMTP configured, outgoing email lands in DEV_OUTBOX (and the log) so
development and tests behave deterministically with no network access.
"""
import logging
import smtplib
from email.message import EmailMessage

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.notification import (
    Notification,
    NotificationEvent,
    NotificationPreference,
)
from app.models.user import User, UserRole

logger = logging.getLogger("truck_crm.notify")

# (to, subject, body, [attachment filenames]) records when SMTP is not configured
DEV_OUTBOX: list[dict] = []
# push notifications land here when FCM is not configured
PUSH_OUTBOX: list[dict] = []

Attachment = tuple[str, bytes, str]  # filename, payload, mime type


def send_email(
    to: str, subject: str, body: str, attachments: list[Attachment] | None = None
) -> bool:
    record = {
        "to": to,
        "subject": subject,
        "body": body,
        "attachments": [a[0] for a in (attachments or [])],
    }
    if not settings.email_enabled:
        DEV_OUTBOX.append(record)
        logger.info("email (dev outbox) -> %s: %s", to, subject)
        return True
    message = EmailMessage()
    message["From"] = settings.SMTP_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    for filename, payload, mime in attachments or []:
        maintype, _, subtype = mime.partition("/")
        message.add_attachment(
            payload, maintype=maintype, subtype=subtype or "octet-stream",
            filename=filename,
        )
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
            smtp.starttls()
            if settings.SMTP_USER:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return True
    except Exception:
        logger.exception("email delivery failed -> %s: %s", to, subject)
        return False


def send_sms(to: str, body: str) -> bool:
    """Config-gated stub: wire Twilio (or similar) here when SMS_ENABLED."""
    if not settings.SMS_ENABLED:
        return False
    logger.info("sms -> %s: %s", to, body)
    return True


def send_push(db: Session, user_id: int, title: str, body: str) -> int:
    """Push to every device the user registered. Without FCM_SERVER_KEY the
    message lands in PUSH_OUTBOX so dev/test behaviour is deterministic."""
    from app.models.portal import DeviceToken

    tokens = db.query(DeviceToken).filter(DeviceToken.user_id == user_id).all()
    if not tokens:
        return 0
    for device in tokens:
        record = {"token": device.token, "title": title, "body": body}
        if not settings.FCM_SERVER_KEY:
            PUSH_OUTBOX.append(record)
            logger.info("push (dev outbox) -> %s: %s", device.token[:12], title)
            continue
        try:
            httpx.post(
                "https://fcm.googleapis.com/fcm/send",
                headers={"Authorization": f"key={settings.FCM_SERVER_KEY}"},
                json={
                    "to": device.token,
                    "notification": {"title": title, "body": body},
                },
                timeout=10,
            ).raise_for_status()
        except Exception:
            logger.exception("push delivery failed for token %s…", device.token[:12])
    return len(tokens)


def _preference(db: Session, user_id: int, event: NotificationEvent):
    return (
        db.query(NotificationPreference)
        .filter(
            NotificationPreference.user_id == user_id,
            NotificationPreference.event == event,
        )
        .first()
    )


def notify_users(
    db: Session,
    company_id: int,
    users: list[User],
    event: NotificationEvent,
    title: str,
    body: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
    dedupe_key: str | None = None,
    attachments: list[Attachment] | None = None,
) -> list[Notification]:
    """Fan a notification out to users, honouring per-user channel preferences.
    With a dedupe_key the whole fan-out happens at most once, ever."""
    if dedupe_key is not None:
        exists = (
            db.query(Notification)
            .filter(Notification.dedupe_key == dedupe_key)
            .first()
        )
        if exists:
            return []

    created: list[Notification] = []
    for index, user in enumerate(users):
        pref = _preference(db, user.id, event)
        in_app = pref.in_app if pref else True
        email_on = pref.email if pref else True
        sms_on = pref.sms if pref else False

        emailed = False
        if email_on and user.email:
            emailed = send_email(user.email, title, body, attachments)
        if sms_on:
            send_sms(user.username, body)
        send_push(db, user.id, title, body)

        if in_app or dedupe_key is not None:
            notification = Notification(
                company_id=company_id,
                user_id=user.id,
                event=event,
                title=title,
                body=body,
                entity_type=entity_type,
                entity_id=entity_id,
                # the key marks the fan-out; only the first row carries it
                dedupe_key=dedupe_key if index == 0 else None,
                emailed=emailed,
            )
            db.add(notification)
            created.append(notification)
    return created


def admins(db: Session, company_id: int) -> list[User]:
    return (
        db.query(User)
        .filter(
            User.company_id == company_id,
            User.role == UserRole.admin,
            User.is_active.is_(True),
        )
        .all()
    )


def dispatch_staff(db: Session, company_id: int) -> list[User]:
    return (
        db.query(User)
        .filter(
            User.company_id == company_id,
            User.role.in_([UserRole.admin, UserRole.dispatcher]),
            User.is_active.is_(True),
        )
        .all()
    )


def driver_users(db: Session, company_id: int, driver_id: int) -> list[User]:
    return (
        db.query(User)
        .filter(
            User.company_id == company_id,
            User.driver_id == driver_id,
            User.is_active.is_(True),
        )
        .all()
    )


def client_users(db: Session, company_id: int, client_id: int) -> list[User]:
    return (
        db.query(User)
        .filter(
            User.company_id == company_id,
            User.client_id == client_id,
            User.role == UserRole.client_user,
            User.is_active.is_(True),
        )
        .all()
    )
