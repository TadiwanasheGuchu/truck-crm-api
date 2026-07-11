# app/schemas/user.py
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.user import UserRole


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole
    driver_id: int | None = None
    client_id: int | None = None
    email: EmailStr | None = None


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole | None = None
    driver_id: int | None = None
    is_active: bool | None = None
    email: EmailStr | None = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    username: str
    role: UserRole
    driver_id: int | None
    client_id: int | None
    is_active: bool
    email: str | None
