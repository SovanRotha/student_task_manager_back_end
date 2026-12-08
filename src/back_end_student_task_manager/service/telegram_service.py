import json
import logging
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from back_end_student_task_manager.core import config

logger = logging.getLogger(__name__)

def send_task_created_telegram(
    task_title: str,
    due_date: datetime | None,
    priority: str,
    category_name: str | None,
) -> bool:
    due_text = due_date.strftime("%b %d, %Y %H:%M") if due_date else "Not set"
    category_text = category_name or "Uncategorized"
    return send_notification_telegram(
        "✅ TASK CREATED",
        f"📝 {task_title}\n"
        f"📅 Due: {due_text}\n"
        f"⚡ Priority: {priority.title()}\n"
        f"📂 Category: {category_text}",
    )


def send_category_created_telegram(name: str, description: str | None) -> bool:
    message = f"📂 {name}"
    if description:
        message += f"\n🗒 {description}"
    return send_notification_telegram("✅ CATEGORY CREATED", message)


def send_notification_telegram(title: str, message: str) -> bool:
    """Send an alert to the configured Telegram chat; return False on failure."""
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        logger.debug("Telegram notification skipped: bot token or chat ID is missing")
        return False

    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": f"Student Task Manager\n{title}\n\n{message}",
    }
    request = Request(
        f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=config.EMAIL_TIMEOUT_SECONDS) as response:
            result = json.loads(response.read().decode("utf-8"))
            if 200 <= response.status < 300 and result.get("ok"):
                return True
            logger.error("Telegram sendMessage returned an unsuccessful response")
    except HTTPError as exc:
        logger.error("Telegram sendMessage failed with HTTP %s", exc.code)
    except (URLError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        logger.exception("Could not send Telegram notification")
    return False
