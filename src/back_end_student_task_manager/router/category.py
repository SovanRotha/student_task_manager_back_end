from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session
from back_end_student_task_manager.database.connection import get_db
from back_end_student_task_manager.controller import category_controller
from back_end_student_task_manager.schema.category import (
    CategoryResponse,
    CategoryCreate,
    CategoryUpdate
)
from back_end_student_task_manager.core.dependencies import get_current_user
from back_end_student_task_manager.model.user import User
from back_end_student_task_manager.service.telegram_service import (
    send_category_created_telegram,
)

router = APIRouter(
    prefix="/categories",
    tags=["Categories"]
)

@router.get("", response_model=list[CategoryResponse], include_in_schema=False)
@router.get("/", response_model=list[CategoryResponse])
def index(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return category_controller.index(db, current_user.id)

@router.get("/{id}", response_model=CategoryResponse)
def show(id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return category_controller.show(db, id, current_user.id)

@router.post("", response_model=CategoryResponse, include_in_schema=False)
@router.post("/", response_model=CategoryResponse)
def create(
    category: CategoryCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    created = category_controller.create(db, category, current_user.id)
    background_tasks.add_task(
        send_category_created_telegram,
        created.name,
        created.description,
    )
    return created

@router.put("/{id}", response_model=CategoryResponse)
def update(id: int, category: CategoryUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return category_controller.update(db, id, category, current_user.id)

@router.delete("/{id}", response_model=CategoryResponse)
def delete(id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return category_controller.delete(db, id, current_user.id)
