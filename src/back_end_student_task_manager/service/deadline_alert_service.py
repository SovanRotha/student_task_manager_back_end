from datetime import datetime, timedelta, timezone
import logging

from sqlalchemy.orm import Session

from back_end_student_task_manager.core import config
from back_end_student_task_manager.database.connection import SessionLocal
from back_end_student_task_manager.model.notification import Notification
from back_end_student_task_manager.model.task import Task
from back_end_student_task_manager.model.user import User
from back_end_student_task_manager.service.email_service import (
    send_deadline_reminder_email,
    send_overdue_task_email,
)
from back_end_student_task_manager.service.firebase_service import (
    send_push_to_user,
)
from back_end_student_task_manager.service.telegram_service import send_notification_telegram

logger = logging.getLogger(__name__)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_remaining_time(now: datetime, due_date: datetime) -> str:
    seconds = max(0, int((due_date - now).total_seconds()))
    if seconds < 60:
        return "in less than a minute"
    minutes = seconds // 60
    if minutes < 60:
        unit = "minute" if minutes == 1 else "minutes"
        return f"in {minutes} {unit}"
    hours = round(seconds / 3600)
    unit = "hour" if hours == 1 else "hours"
    return f"in {hours} {unit}"


def process_upcoming_deadline_alerts(
    db: Session,
    *,
    user_id: int | None = None,
    reminder_hours: int | None = None,
    now: datetime | None = None,
) -> dict:
    """Create in-app notifications and deliver upcoming and overdue alerts."""
    current_time = _as_utc(now or datetime.now(timezone.utc))
    hours = reminder_hours if reminder_hours is not None else config.DEADLINE_REMINDER_HOURS
    window_end = current_time + timedelta(hours=hours)

    query = (
        db.query(Task, User)
        .join(User, Task.user_id == User.id)
        .filter(
            User.status == "active",
            Task.due_date.isnot(None),
            Task.completed_at.is_(None),
            Task.status != "completed",
            Task.due_date >= current_time,
            Task.due_date <= window_end,
        )
        .order_by(Task.due_date.asc())
    )
    if user_id is not None:
        query = query.filter(Task.user_id == user_id)

    upcoming_candidates = query.all()
    overdue_query = (
        db.query(Task, User)
        .join(User, Task.user_id == User.id)
        .filter(
            User.status == "active",
            Task.due_date.isnot(None),
            Task.completed_at.is_(None),
            Task.status != "completed",
            Task.due_date < current_time,
        )
        .order_by(Task.due_date.asc())
    )
    if user_id is not None:
        overdue_query = overdue_query.filter(Task.user_id == user_id)
    overdue_candidates = overdue_query.all()

    # Tuple fields: notification, user, task, due time, remaining text, alert kind.
    pending_alerts: list[tuple[Notification, User, Task, datetime, str, str]] = []

    for task, user in upcoming_candidates:
        due_utc = _as_utc(task.due_date)
        if (
            task.deadline_notified_due_date is not None
            and _as_utc(task.deadline_notified_due_date) == due_utc
        ):
            continue

        remaining_text = _format_remaining_time(current_time, due_utc)
        title = f"Deadline approaching: {task.title}"[:100]
        message = (
            f"Task '{task.title}' is due {remaining_text} "
            f"({due_utc.strftime('%Y-%m-%d %H:%M UTC')})."
        )[:255]

        notification = Notification(
            user_id=user.id,
            task_id=task.id,
            title=title,
            message=message,
            notification_type="deadline_reminder",
        )
        db.add(notification)
        task.deadline_notified_due_date = task.due_date
        pending_alerts.append((notification, user, task, due_utc, remaining_text, "deadline_reminder"))

    for task, user in overdue_candidates:
        due_utc = _as_utc(task.due_date)
        due_text = due_utc.strftime("%Y-%m-%d %H:%M UTC")
        # The type + due date in the message makes overdue delivery idempotent
        # across polling cycles, and allows a changed due date to alert again.
        already_alerted = (
            db.query(Notification.id)
            .filter(
                Notification.user_id == user.id,
                Notification.task_id == task.id,
                Notification.notification_type == "deadline_overdue",
                Notification.message.contains(due_text),
            )
            .first()
        )
        if already_alerted:
            continue

        title = f"Task overdue: {task.title}"[:100]
        message = f"Task '{task.title}' was due {due_text} and is still incomplete."[:255]
        notification = Notification(
            user_id=user.id,
            task_id=task.id,
            title=title,
            message=message,
            notification_type="deadline_overdue",
        )
        db.add(notification)
        pending_alerts.append((notification, user, task, due_utc, "overdue", "deadline_overdue"))

    if pending_alerts:
        db.commit()
        for notification, _, _, _, _, _ in pending_alerts:
            db.refresh(notification)

    emails_sent = 0
    pushes_sent = 0
    telegram_sent = 0
    for notification, user, task, due_utc, remaining_text, alert_kind in pending_alerts:
        if alert_kind == "deadline_overdue":
            sent = send_overdue_task_email(
                recipient=user.email,
                user_name=user.name,
                task_title=task.title,
                due_date=due_utc,
                task_priority=task.priority,
            )
        else:
            sent = send_deadline_reminder_email(
                recipient=user.email,
                user_name=user.name,
                task_title=task.title,
                due_date=due_utc,
                remaining_text=remaining_text,
                task_priority=task.priority,
            )
        if sent:
            emails_sent += 1

        if send_notification_telegram(notification.title, notification.message):
            telegram_sent += 1

        push_result = send_push_to_user(
            db,
            user_id=user.id,
            title=notification.title,
            body=notification.message,
            data={
                "type": alert_kind,
                "task_id": str(task.id),
                "notification_id": str(notification.id),
            },
        )
        pushes_sent += push_result["sent"]

    return {
        "checked": len(upcoming_candidates) + len(overdue_candidates),
        "notifications_created": len(pending_alerts),
        "emails_sent": emails_sent,
        "telegram_sent": telegram_sent,
        "pushes_sent": pushes_sent,
        "notifications": [item[0] for item in pending_alerts],
    }


def run_deadline_alert_cycle(user_id: int | None = None) -> dict:
    """Run a deadline alert check inside a standalone DB session."""
    db = SessionLocal()
    try:
        return process_upcoming_deadline_alerts(db, user_id=user_id)
    except Exception:
        db.rollback()
        logger.exception("Failed while processing upcoming deadline alerts")
        raise
    finally:
        db.close()


def check_user_deadlines_in_background(user_id: int) -> None:
    """Safely check upcoming deadlines for a user in a FastAPI background task."""
    try:
        run_deadline_alert_cycle(user_id=user_id)
    except Exception:
        logger.exception(
            "Background deadline check failed for user_id=%s", user_id
        )
