import os
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(ENV_FILE)

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "student_task_manager")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
JWT_SECRET_KEY = (
    os.getenv("JWT_SECRET_KEY", "").strip()
    or "development-only-change-me"
)
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

EMAIL_HOST = os.getenv("EMAIL_HOST")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_FROM = os.getenv("MAIL_FROM") or os.getenv("EMAIL_FROM", EMAIL_USERNAME)
EMAIL_REPLY_TO = (
    os.getenv("MAIL_REPLY_TO")
    or os.getenv("EMAIL_REPLY_TO")
    or EMAIL_USERNAME
    or EMAIL_FROM
)
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_TIMEOUT_SECONDS = int(os.getenv("EMAIL_TIMEOUT_SECONDS", "10"))
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
EMAIL_PROVIDER = os.getenv(
    "EMAIL_PROVIDER", "resend" if RESEND_API_KEY else "smtp"
).strip().lower()

# Telegram Bot API notifications. TELEBOT_TOKEN is accepted for compatibility
# with python-telegram-bot/telebot naming; a destination chat ID is also needed.
TELEGRAM_BOT_TOKEN = (
    os.getenv("TELEGRAM_BOT_TOKEN")
    or os.getenv("TELEBOT_TOKEN")
    or os.getenv("TELEGRAM_TOKEN")
    or ""
).strip()
TELEGRAM_CHAT_ID = (
    os.getenv("TELEGRAM_CHAT_ID")
    or os.getenv("TELEBOT_CHAT_ID")
    or ""
).strip()

GOOGLE_CLIENT_ID = (
    os.getenv("GOOGLE_CLIENT_ID", "").strip()
    or (dotenv_values(ENV_FILE).get("GOOGLE_CLIENT_ID") or "").strip()
)

DEADLINE_REMINDER_HOURS = max(1, int(os.getenv("DEADLINE_REMINDER_HOURS", "1")))
DEADLINE_CHECK_INTERVAL_SECONDS = max(
    30, int(os.getenv("DEADLINE_CHECK_INTERVAL_SECONDS", "60"))
)
DEADLINE_ALERT_ENABLED = os.getenv("DEADLINE_ALERT_ENABLED", "true").lower() == "true"

FIREBASE_CREDENTIALS_PATH = os.getenv("FIREBASE_CREDENTIALS_PATH")
FIREBASE_CREDENTIALS_JSON = os.getenv("FIREBASE_CREDENTIALS_JSON")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
