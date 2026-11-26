from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from back_end_student_task_manager.core import config
from back_end_student_task_manager.core.security import verify_password
from back_end_student_task_manager.model.user import User


class GoogleAuthConfigError(RuntimeError):
    """Raised when Google OAuth configuration is missing."""


class InvalidGoogleTokenError(ValueError):
    """Raised when a Google ID token fails verification."""


class GoogleAuthServiceUnavailableError(RuntimeError):
    """Raised when Google token verification cannot reach Google's certificates."""


class InactiveAccountError(PermissionError):
    """Raised when the matched user account is not active."""


class AccountConflictError(ValueError):
    """Raised when an email is already linked to a different Google account."""


def authenticate_user(db: Session, email: str, password: str):
    user = db.query(User).filter(
        func.lower(User.email) == email.strip().lower()
    ).first()

    if not user or not user.password:
        return None

    if not verify_password(password, user.password):
        return None

    return user


def _allowed_google_client_ids() -> list[str]:
    return [
        client_id.strip()
        for client_id in (config.GOOGLE_CLIENT_ID or "").split(",")
        if client_id.strip()
    ]


def verify_google_id_token(token: str) -> dict:
    """Verify a Google ID token and return its validated claims."""
    allowed_client_ids = _allowed_google_client_ids()
    if not allowed_client_ids:
        raise GoogleAuthConfigError("GOOGLE_CLIENT_ID is not configured")

    request = google_requests.Request()
    expected_audience = allowed_client_ids[0] if len(allowed_client_ids) == 1 else None

    try:
        id_info = google_id_token.verify_oauth2_token(
            token,
            request,
            audience=expected_audience,
        )
    except ValueError as exc:
        raise InvalidGoogleTokenError("Invalid or expired Google ID token") from exc
    except GoogleAuthError as exc:
        raise GoogleAuthServiceUnavailableError(
            "Unable to verify Google ID token at this time"
        ) from exc

    if len(allowed_client_ids) > 1 and id_info.get("aud") not in allowed_client_ids:
        raise InvalidGoogleTokenError("Google ID token audience is not allowed")

    google_sub = id_info.get("sub")
    email = id_info.get("email")
    email_verified = id_info.get("email_verified")

    if not isinstance(google_sub, str) or not google_sub.strip():
        raise InvalidGoogleTokenError("Google ID token is missing subject")
    if not isinstance(email, str) or not email.strip():
        raise InvalidGoogleTokenError("Google ID token is missing email")
    if email_verified is not True:
        raise InvalidGoogleTokenError("Google account email is not verified")

    return id_info


def _find_user_for_google(db: Session, google_sub: str, email: str) -> User | None:
    user = db.query(User).filter(User.google_id == google_sub).first()
    if user:
        return user
    return db.query(User).filter(func.lower(User.email) == email).first()


def authenticate_with_google(db: Session, token: str) -> tuple[User, bool]:
    """Authenticate an existing user or register a new user from a Google ID token."""
    id_info = verify_google_id_token(token)

    google_sub = id_info["sub"].strip()
    email = id_info["email"].strip().lower()
    picture = id_info.get("picture")
    if not isinstance(picture, str) or not picture.strip():
        picture = None

    raw_name = id_info.get("name")
    default_name = email.split("@", 1)[0]
    name = (
        raw_name.strip()
        if isinstance(raw_name, str) and raw_name.strip()
        else default_name
    )[:100]

    user = _find_user_for_google(db, google_sub, email)
    if user:
        if user.status != "active":
            raise InactiveAccountError("User account is not active")
        if user.google_id and user.google_id != google_sub:
            raise AccountConflictError(
                "This email is already linked to another Google account"
            )

        updated = False
        if not user.google_id:
            user.google_id = google_sub
            updated = True
        if not user.profile and picture:
            user.profile = picture
            updated = True

        if updated:
            db.commit()
            db.refresh(user)

        return user, False

    new_user = User(
        name=name,
        email=email,
        password=None,
        google_id=google_sub,
        auth_provider="google",
        role="user",
        profile=picture,
        status="active",
    )
    db.add(new_user)
    try:
        db.commit()
        db.refresh(new_user)
        return new_user, True
    except IntegrityError:
        db.rollback()
        existing_user = _find_user_for_google(db, google_sub, email)
        if existing_user:
            if existing_user.status != "active":
                raise InactiveAccountError("User account is not active")
            if existing_user.google_id and existing_user.google_id != google_sub:
                raise AccountConflictError(
                    "This email is already linked to another Google account"
                )
            return existing_user, False
        raise
