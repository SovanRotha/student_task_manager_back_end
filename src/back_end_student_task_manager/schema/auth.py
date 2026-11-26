from pydantic import AliasChoices, BaseModel, EmailStr, Field, field_validator

from back_end_student_task_manager.schema.user import UserResponse


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(
        min_length=1,
        validation_alias=AliasChoices("id_token", "credential"),
    )

    @field_validator("id_token")
    @classmethod
    def validate_id_token_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("id_token must not be empty")
        return stripped


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


class GoogleAuthResponse(TokenResponse):
    user: UserResponse
    is_new_user: bool