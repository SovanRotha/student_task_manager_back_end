import json
import logging
from pathlib import Path
import threading

import firebase_admin
from firebase_admin import credentials, messaging
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError, ProgrammingError

from back_end_student_task_manager.core import config
from back_end_student_task_manager.database.connection import SessionLocal
from back_end_student_task_manager.model.device_token import DeviceToken

logger = logging.getLogger(__name__)

_firebase_lock = threading.Lock()


def _get_firebase_app():
    """Lazily initialize and return the default Firebase app, or None if unconfigured."""
    with _firebase_lock:
        if firebase_admin._apps:
            return firebase_admin.get_app()

        cred = None
        if config.FIREBASE_CREDENTIALS_JSON:
            try:
                cred_info = json.loads(config.FIREBASE_CREDENTIALS_JSON)
                cred = credentials.Certificate(cred_info)
            except (ValueError, TypeError):
                logger.exception("Invalid FIREBASE_CREDENTIALS_JSON configuration")
                return None
        elif config.FIREBASE_CREDENTIALS_PATH:
            cred_path = Path(config.FIREBASE_CREDENTIALS_PATH)
            if not cred_path.is_file():
                logger.warning(
                    "Firebase credentials file not found at %s", cred_path
                )
                return None
            cred = credentials.Certificate(str(cred_path))
        else:
            logger.warning(
                "Firebase not configured: set FIREBASE_CREDENTIALS_PATH or FIREBASE_CREDENTIALS_JSON"
            )
            return None

        return firebase_admin.initialize_app(cred)


def register_device_token(
    db: Session,
    user_id: int,
    token: str,
    platform: str = "web",
) -> DeviceToken:
    """Create or reassign a device FCM token for a user."""
    cleaned_token = token.strip()
    cleaned_platform = (platform or "web").strip()[:30] or "web"

    existing = db.query(DeviceToken).filter(DeviceToken.token == cleaned_token).first()
    if existing:
        existing.user_id = user_id
        existing.platform = cleaned_platform
        db.commit()
        db.refresh(existing)
        return existing

    device_token = DeviceToken(
        user_id=user_id,
        token=cleaned_token,
        platform=cleaned_platform,
    )
    db.add(device_token)
    db.commit()
    db.refresh(device_token)
    return device_token


def unregister_device_token(db: Session, user_id: int, token: str) -> bool:
    """Remove a registered FCM device token belonging to the user."""
    cleaned_token = token.strip()
    device_token = (
        db.query(DeviceToken)
        .filter(DeviceToken.user_id == user_id, DeviceToken.token == cleaned_token)
        .first()
    )
    if not device_token:
        return False

    db.delete(device_token)
    db.commit()
    return True


def list_user_device_tokens(db: Session, user_id: int) -> list[DeviceToken]:
    try:
        return (
            db.query(DeviceToken)
            .filter(DeviceToken.user_id == user_id)
            .order_by(DeviceToken.id.desc())
            .all()
        )
    except (OperationalError, ProgrammingError):
        db.rollback()
        return []


def send_push_to_user(
    db: Session,
    user_id: int,
    title: str,
    body: str,
    data: dict[str, str] | None = None,
) -> dict:
    """Send an FCM push notification to all registered devices for a user."""
    device_tokens = list_user_device_tokens(db, user_id)
    if not device_tokens:
        return {"sent": 0, "failed": 0, "removed_invalid": 0}

    app = _get_firebase_app()
    if app is None:
        return {"sent": 0, "failed": len(device_tokens), "removed_invalid": 0}

    tokens = [item.token for item in device_tokens]
    string_data = {str(k): str(v) for k, v in (data or {}).items()}
    message = messaging.MulticastMessage(
        notification=messaging.Notification(
            title=title[:100],
            body=body[:255],
        ),
        data=string_data,
        tokens=tokens,
    )

    try:
        batch_response = messaging.send_each_for_multicast(message, app=app)
    except Exception:
        logger.exception("Failed sending Firebase push notifications to user_id=%s", user_id)
        return {"sent": 0, "failed": len(tokens), "removed_invalid": 0}

    invalid_tokens: list[str] = []
    for token, resp in zip(tokens, batch_response.responses):
        if resp.success:
            continue
        exc = resp.exception
        code = getattr(exc, "code", None)
        if isinstance(exc, messaging.UnregisteredError) or code in (
            "UNREGISTERED",
            "INVALID_ARGUMENT",
            "SENDER_ID_MISMATCH",
        ):
            invalid_tokens.append(token)

    removed_invalid = 0
    if invalid_tokens:
        removed_invalid = (
            db.query(DeviceToken)
            .filter(DeviceToken.token.in_(invalid_tokens))
            .delete(synchronize_session=False)
        )
        db.commit()

    return {
        "sent": batch_response.success_count,
        "failed": batch_response.failure_count,
        "removed_invalid": removed_invalid,
    }


def send_push_to_user_in_background(
    user_id: int,
    title: str,
    body: str,
    data: dict[str, str] | None = None,
) -> None:
    """Send an FCM push notification in a standalone DB session for FastAPI BackgroundTasks."""
    db = SessionLocal()
    try:
        send_push_to_user(db, user_id=user_id, title=title, body=body, data=data)
    except Exception:
        db.rollback()
        logger.exception(
            "Background Firebase push notification failed for user_id=%s", user_id
        )
    finally:
        db.close()
