from datetime import datetime
import html
import json
import logging
import smtplib
import ssl
from email.message import EmailMessage
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from back_end_student_task_manager.core import config

logger = logging.getLogger(__name__)


def _render_email_card(heading: str, accent_color: str, body_html: str) -> str:
    escaped_heading = html.escape(heading)
    return (
        "<html><body style='font-family: Arial, sans-serif; color: #1E293B;'>"
        "<div style='max-width: 560px; margin: 0 auto; padding: 20px; border: 1px solid #E2E8F0; border-radius: 12px;'>"
        f"<h2 style='margin-top: 0; color: {accent_color};'>{escaped_heading}</h2>"
        f"{body_html}"
        "<p style='color: #64748B; font-size: 13px;'>Student Task Manager</p>"
        "</div></body></html>"
    )


def send_notification_email(
    recipient: str,
    title: str,
    message: str,
    html_body: str | None = None,
) -> bool:
    """Send a notification email. Returns False if the provider is misconfigured or fails."""
    if not recipient or not config.EMAIL_FROM:
        logger.warning("Email not sent: recipient or EMAIL_FROM is missing")
        return False

    logger.info("Sending notification email through provider=%s", config.EMAIL_PROVIDER)

    safe_title = " ".join(title.splitlines()).strip() or "You have a notification"
    email = EmailMessage()
    email["Subject"] = f"Student Task Manager: {safe_title}"
    email["From"] = config.EMAIL_FROM
    email["To"] = recipient
    if config.EMAIL_REPLY_TO:
        email["Reply-To"] = config.EMAIL_REPLY_TO
    email.set_content(f"{safe_title}\n\n{message}")
    if html_body:
        email.add_alternative(html_body, subtype="html")

    if config.EMAIL_PROVIDER == "resend":
        return _send_with_resend(recipient, safe_title, message, html_body)

    if config.EMAIL_PROVIDER != "smtp":
        logger.error("Email not sent: unsupported EMAIL_PROVIDER %r", config.EMAIL_PROVIDER)
        return False
    if not config.EMAIL_HOST:
        logger.warning("Email not sent: configure EMAIL_HOST for SMTP")
        return False

    try:
        if config.EMAIL_PORT == 465:
            with smtplib.SMTP_SSL(
                config.EMAIL_HOST,
                config.EMAIL_PORT,
                timeout=config.EMAIL_TIMEOUT_SECONDS,
                context=ssl.create_default_context(),
            ) as smtp:
                _login_and_send(smtp, email)
        else:
            with smtplib.SMTP(
                config.EMAIL_HOST,
                config.EMAIL_PORT,
                timeout=config.EMAIL_TIMEOUT_SECONDS,
            ) as smtp:
                if config.EMAIL_USE_TLS:
                    smtp.starttls(context=ssl.create_default_context())
                _login_and_send(smtp, email)
        logger.info("Notification email accepted by SMTP")
        return True
    except (OSError, smtplib.SMTPException):
        logger.exception("Could not send notification email to %s", recipient)
        return False


def _send_with_resend(
    recipient: str,
    title: str,
    message: str,
    html_body: str | None,
) -> bool:
    """Send email through Resend's HTTPS API (works where outbound SMTP is blocked)."""
    if not config.RESEND_API_KEY:
        logger.error("Email not sent: RESEND_API_KEY is required for the Resend provider")
        return False

    payload = {
        "from": config.EMAIL_FROM,
        "to": [recipient],
        "subject": f"Student Task Manager: {title}",
        "text": f"{title}\n\n{message}",
    }
    if config.EMAIL_REPLY_TO:
        payload["reply_to"] = [config.EMAIL_REPLY_TO]
    if html_body:
        payload["html"] = html_body

    request = Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config.RESEND_API_KEY}",
            "Content-Type": "application/json",
            # Cloudflare rejects Python-urllib's default User-Agent with HTTP 403 (1010).
            "User-Agent": "StudentTaskManager/1.0",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=config.EMAIL_TIMEOUT_SECONDS) as response:
            if 200 <= response.status < 300:
                try:
                    response_body = json.loads(response.read().decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    response_body = {}
                logger.info(
                    "Notification email accepted by Resend; id=%s",
                    response_body.get("id", "unknown"),
                )
                return True
            logger.error("Resend email request returned HTTP %s", response.status)
            return False
    except HTTPError as exc:
        # Include the provider's response so configuration errors (such as an
        # unverified sender) are visible in Railway logs, without logging the API key.
        error_detail = exc.read().decode("utf-8", errors="replace")
        logger.error(
            "Resend email request failed with HTTP %s: %s",
            exc.code,
            error_detail[:1000],
        )
    except (URLError, OSError):
        logger.exception("Could not connect to Resend email API")
    return False


def send_deadline_reminder_email(
    recipient: str,
    user_name: str,
    task_title: str,
    due_date: datetime,
    remaining_text: str,
    task_priority: str | None = None,
) -> bool:
    """Send a formatted upcoming-deadline reminder email (compatible with Gmail SMTP)."""
    due_str = due_date.strftime("%Y-%m-%d %H:%M UTC")
    priority_label = (task_priority or "medium").capitalize()
    title = f"Deadline approaching: {task_title}"
    plain_message = (
        f"Hi {user_name},\n\n"
        f"Your task \"{task_title}\" is due {remaining_text} (due {due_str}).\n"
        f"Priority: {priority_label}\n\n"
        "Log in to Student Task Manager to review or complete it."
    )

    body_html = (
        f"<p>Hi {html.escape(user_name)},</p>"
        f"<p>Your task <strong>{html.escape(task_title)}</strong> is due "
        f"<strong>{html.escape(remaining_text)}</strong>.</p>"
        "<ul style='padding-left: 18px;'>"
        f"<li><strong>Due date:</strong> {html.escape(due_str)}</li>"
        f"<li><strong>Priority:</strong> {html.escape(priority_label)}</li>"
        "</ul>"
    )
    return send_notification_email(
        recipient=recipient,
        title=title,
        message=plain_message,
        html_body=_render_email_card("Upcoming Task Deadline", "#5145CD", body_html),
    )


def send_overdue_task_email(
    recipient: str,
    user_name: str,
    task_title: str,
    due_date: datetime,
    task_priority: str | None = None,
) -> bool:
    """Send a notice that an incomplete task is past its deadline."""
    due_str = due_date.strftime("%Y-%m-%d %H:%M UTC")
    priority_label = (task_priority or "medium").capitalize()
    title = f"Task overdue: {task_title}"
    plain_message = (
        f"Hi {user_name},\n\n"
        f'Your task "{task_title}" was due {due_str} and is still incomplete.\n'
        f"Priority: {priority_label}\n\n"
        "Log in to Student Task Manager to review or complete it."
    )
    body_html = (
        f"<p>Hi {html.escape(user_name)},</p>"
        f"<p>Your task <strong>{html.escape(task_title)}</strong> is overdue.</p>"
        "<ul style='padding-left: 18px;'>"
        f"<li><strong>Due date:</strong> {html.escape(due_str)}</li>"
        f"<li><strong>Priority:</strong> {html.escape(priority_label)}</li>"
        "</ul>"
    )
    return send_notification_email(
        recipient=recipient,
        title=title,
        message=plain_message,
        html_body=_render_email_card("Task Deadline Passed", "#DC2626", body_html),
    )


def send_task_created_email(
    recipient: str,
    user_name: str,
    task_title: str,
    due_date: datetime | None = None,
    task_priority: str | None = None,
) -> bool:
    """Send an email confirming a new task was created successfully."""
    priority_label = (task_priority or "medium").capitalize()
    due_str = due_date.strftime("%Y-%m-%d %H:%M UTC") if due_date else "No due date"
    title = f"Task created: {task_title}"
    plain_message = (
        f"Hi {user_name},\n\n"
        f"Your task \"{task_title}\" has been created successfully.\n"
        f"Due date: {due_str}\n"
        f"Priority: {priority_label}\n"
    )
    body_html = (
        f"<p>Hi {html.escape(user_name)},</p>"
        f"<p>Your task <strong>{html.escape(task_title)}</strong> has been created successfully.</p>"
        "<ul style='padding-left: 18px;'>"
        f"<li><strong>Due date:</strong> {html.escape(due_str)}</li>"
        f"<li><strong>Priority:</strong> {html.escape(priority_label)}</li>"
        "</ul>"
    )
    return send_notification_email(
        recipient=recipient,
        title=title,
        message=plain_message,
        html_body=_render_email_card("Task Created Successfully", "#0EA5E9", body_html),
    )


def send_task_completed_email(
    recipient: str,
    user_name: str,
    task_title: str,
) -> bool:
    """Send a congratulatory email when a task is marked completed."""
    title = f"Task completed: {task_title}"
    plain_message = (
        f"Hi {user_name},\n\n"
        f"Congratulations! You completed your task \"{task_title}\".\n"
        "Keep up the great work!"
    )
    body_html = (
        f"<p>Hi {html.escape(user_name)},</p>"
        f"<p>Congratulations! You completed your task <strong>{html.escape(task_title)}</strong>.</p>"
        "<p>Keep up the great work!</p>"
    )
    return send_notification_email(
        recipient=recipient,
        title=title,
        message=plain_message,
        html_body=_render_email_card("Congratulations! Task Done", "#16A34A", body_html),
    )


def _login_and_send(smtp: smtplib.SMTP, email: EmailMessage) -> None:
    if config.EMAIL_USERNAME:
        smtp.login(config.EMAIL_USERNAME, config.EMAIL_PASSWORD or "")
    smtp.send_message(email)
