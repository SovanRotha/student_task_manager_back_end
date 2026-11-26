from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from back_end_student_task_manager.database.connection import get_db
from back_end_student_task_manager.controller import auth_controller
from back_end_student_task_manager.schema.auth import (
    GoogleAuthRequest,
    GoogleAuthResponse,
    LoginRequest,
    TokenResponse,
)
from back_end_student_task_manager.core.dependencies import get_current_user
from back_end_student_task_manager.schema.user import UserCreate, UserResponse
from back_end_student_task_manager.controller import user_controller


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)

registration_router = APIRouter(tags=["Authentication"])

# Public account registration
@registration_router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(user: UserCreate, db: Session = Depends(get_db)):
    return user_controller.create(db, user)


# Login
@router.post("/login", response_model=TokenResponse)
def login(
    credentials: LoginRequest,
    db: Session = Depends(get_db)
):
    return auth_controller.login(
        db,
        credentials.email,
        credentials.password
    )


# Login or register with Google ID token
@router.post("/google", response_model=GoogleAuthResponse)
def google_auth(
    payload: GoogleAuthRequest,
    db: Session = Depends(get_db),
):
    return auth_controller.google_auth(db, payload.id_token)


# Get current authenticated user
@router.get("/me", response_model=UserResponse)
def me(
    current_user = Depends(get_current_user)
):
    return current_user
