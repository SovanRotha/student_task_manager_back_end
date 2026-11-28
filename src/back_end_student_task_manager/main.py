
import asyncio
from contextlib import asynccontextmanager, suppress
import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from back_end_student_task_manager.core import config
from back_end_student_task_manager.core.dependencies import get_current_user

from back_end_student_task_manager.router import (
    dashboard,
    task,
    user,
    category,
    notification,
    activity,
    auth,
)

from back_end_student_task_manager.service import deadline_alert_service

logger = logging.getLogger(__name__)


async def _deadline_alert_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(
                deadline_alert_service.run_deadline_alert_cycle
            )
        except Exception:
            logger.exception("Periodic deadline alert cycle failed")

        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=config.DEADLINE_CHECK_INTERVAL_SECONDS,
            )
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop_event = asyncio.Event()
    alert_task = None

    if config.DEADLINE_ALERT_ENABLED:
        alert_task = asyncio.create_task(
            _deadline_alert_loop(stop_event)
        )

    try:
        yield
    finally:
        if alert_task is not None:
            stop_event.set()
            alert_task.cancel()

            with suppress(asyncio.CancelledError):
                await alert_task


app = FastAPI(
    title="Student Task Manager API",
    description="API for managing student tasks",
    version="1.0.0",
    redirect_slashes=False,
    lifespan=lifespan,
)


# CORS: Local development + Production frontend
allowed_origins = [
    "http://localhost:3001",
    "https://student-task-manager-front-end-1nmk.vercel.app",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Protected API routes
app.include_router(
    dashboard.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    user.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    category.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    task.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    notification.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    activity.router,
    prefix="/api",
    dependencies=[Depends(get_current_user)],
)


# Authentication and registration routes
app.include_router(auth.router, prefix="/api")
app.include_router(auth.registration_router, prefix="/api")


@app.get("/")
def home():
    return {
        "message": "Welcome to Student Task Manager API"
    }
