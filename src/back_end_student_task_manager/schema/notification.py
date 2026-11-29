from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class NotificationResponse(BaseModel):
    id: int
    user_id: int
    task_id: int | None = None
    message: str
    is_read: bool
    title: str
    notification_type: str
    read_at: datetime | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class NotificationCreate(BaseModel):
    user_id: int | None = None
    task_id: int | None = None
    message: str = Field(min_length=2, max_length=255)
    title: str = Field(min_length=2, max_length=100)
    type: str = Field(min_length=2, max_length=50)


class NotificationUpdate(BaseModel):
    task_id: int | None = None
    message: str | None = Field(default=None, min_length=2, max_length=255)
    is_read: bool | None = None
    title: str | None = Field(default=None, min_length=2, max_length=100)
    type: str | None = Field(default=None, min_length=2, max_length=50)
    read_at: datetime | None = None


class DeadlineCheckResponse(BaseModel):
    checked: int
    notifications_created: int
    emails_sent: int
    telegram_sent: int = 0
    pushes_sent: int = 0
    notifications: list[NotificationResponse]


class FcmTokenRegisterRequest(BaseModel):
    token: str = Field(min_length=10, max_length=512)
    platform: str = Field(default="web", min_length=2, max_length=30)


class FcmTokenResponse(BaseModel):
    id: int
    user_id: int
    token: str
    platform: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PushDeliveryResponse(BaseModel):
    sent: int
    failed: int
    removed_invalid: int
