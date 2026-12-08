from sqlalchemy.orm import Session
from fastapi import APIRouter, BackgroundTasks, Depends
from back_end_student_task_manager.core import config
from back_end_student_task_manager.database.connection import get_db
from back_end_student_task_manager.controller import task_controller
from back_end_student_task_manager.schema.task import (
    TaskResponse,
    TaskCreate,
    TaskUpdate
)
from back_end_student_task_manager.core.dependencies import get_current_user
from back_end_student_task_manager.model.user import User
from back_end_student_task_manager.service.deadline_alert_service import (
    check_user_deadlines_in_background,
)
from back_end_student_task_manager.service.email_service import (
    send_task_completed_email,
    send_task_created_email,
)
from back_end_student_task_manager.service.telegram_service import (
    send_notification_telegram,
    send_task_created_telegram,
)

router = APIRouter(
    prefix="/tasks",
    tags=["Tasks"]
)

@router.get("", response_model=list[TaskResponse], include_in_schema=False)
@router.get("/", response_model=list[TaskResponse])
def index(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return task_controller.index(db, current_user.id)

@router.get("/{id}", response_model=TaskResponse)
def show(id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return task_controller.show(db, id, current_user.id)

@router.post("", response_model=TaskResponse, include_in_schema=False)
@router.post("/", response_model=TaskResponse)
def create(
    task: TaskCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    created = task_controller.create(db, task, current_user.id)
    background_tasks.add_task(
        send_task_created_email,
        current_user.email,
        current_user.name,
        created.title,
        created.due_date,
        created.priority,
    )
    background_tasks.add_task(
        send_task_created_telegram,
        created.title,
        created.due_date,
        created.priority,
        created.category.name if created.category else None,
    )
    if (
        config.DEADLINE_ALERT_ENABLED
        and created.due_date is not None
        and created.completed_at is None
        and created.status != "completed"
    ):
        background_tasks.add_task(check_user_deadlines_in_background, current_user.id)
    return created

@router.put("/{id}", response_model=TaskResponse)
def update(
    id: int,
    task: TaskUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    updated, just_completed = task_controller.update_with_events(db, id, task, current_user.id)
    if just_completed:
        background_tasks.add_task(
            send_task_completed_email,
            current_user.email,
            current_user.name,
            updated.title,
        )
        background_tasks.add_task(
            send_notification_telegram,
            f"Task completed: {updated.title}",
            f"Congratulations, {current_user.name}! You completed your task.",
        )
    elif (
        config.DEADLINE_ALERT_ENABLED
        and updated.due_date is not None
        and updated.completed_at is None
        and updated.status != "completed"
    ):
        background_tasks.add_task(check_user_deadlines_in_background, current_user.id)
    return updated

@router.delete("/{id}", response_model=TaskResponse)
def delete(id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return task_controller.delete(db, id, current_user.id)
