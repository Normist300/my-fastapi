import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
)

from app.db.enums import TaskStatus


# region Mixins
class IDMixin(BaseModel):
    id: uuid.UUID


class TimestampMixin(BaseModel):
    created_at: datetime
    updated_at: datetime

class GroupsIdsMixin(BaseModel):
    group_id: uuid.UUID | None
    created_by_id: uuid.UUID | None
    assignee_id:  uuid.UUID | None


class ORMReadMixin(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# endregion


# region User
class AccessToken(BaseModel):
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"


class SessionTokens(BaseModel):
    """Результат сервиса для роутера: access — в тело ответа, refresh — в cookie."""

    access: AccessToken = Field(repr=False)
    refresh_token: SecretStr
    expires_at: datetime


class UserBase(BaseModel):
    """НЕ давать заполнять клиенту"""

    email: EmailStr = Field(max_length=255)
    is_active: bool = True
    is_superuser: bool = False
    full_name: str | None = Field(default=None, max_length=255)


# Для заполнения клиентом
class UserRegister(BaseModel):
    """Для заполнения клиентом"""

    email: EmailStr = Field(max_length=255)
    password: SecretStr = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


class UserUpdate(BaseModel):
    """Для заполнения клиентом"""
    # email: EmailStr = Field(max_length=255)
    full_name: str | None = Field(default=None, max_length=255)


# Для вывода
class UserPublic(IDMixin, TimestampMixin, ORMReadMixin):
    full_name: str | None = Field(default=None, max_length=255)


class UserRegistered(UserPublic):
    email: EmailStr


class UserRead(UserBase, IDMixin, TimestampMixin, ORMReadMixin): ...


class UserReadWithOwnTasks(UserRead):
    tasks_created_by_user: list[TaskRead]
# endregion


# region Task
def validate_due_at_format(value: object) -> object:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})",
        value,
    ):
        return value
    raise ValueError("due_at must be an RFC 3339 datetime with a UTC offset")


def normalize_due_at(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError as exc:
        raise ValueError("due_at is outside the supported UTC datetime range") from exc


TaskDueAt = Annotated[
    AwareDatetime,
    BeforeValidator(validate_due_at_format),
    AfterValidator(normalize_due_at),
]


class TaskBase(GroupsIdsMixin):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)
    status: TaskStatus = TaskStatus.TODO
    due_at: TaskDueAt | None = None


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)
    status: TaskStatus = TaskStatus.TODO
    due_at: TaskDueAt | None = None
    group_id: uuid.UUID | None = None
    assignee_id: uuid.UUID | None = None


class TaskUpdate(BaseModel):
    title: str = Field(default="DEFAULT_VALUE", min_length=1, max_length=255)
    # если pydantic >= 2.14 (вышел 8 октября 2026), то можно так:
    # title: str | MISSING = Field(default=MISSING, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)
    status: TaskStatus = TaskStatus.TODO
    due_at: TaskDueAt | None = None
    assignee_id: uuid.UUID | None = None



class TaskRead(TaskBase, IDMixin, TimestampMixin, ORMReadMixin): ...
# endregion


#region Group
class GroupBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    owner_id: uuid.UUID

class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)

class GroupUpdate(BaseModel):
    name: str = Field(default="DEFAULT_VALUE", min_length=1, max_length=255)

class GroupRead(GroupBase, IDMixin, TimestampMixin, ORMReadMixin): ...

class GroupWithTasks(GroupRead):
    tasks: list[TaskRead]
#endregion

#region GroupMember
class GroupMemberBase(BaseModel):
    group_id: uuid.UUID
    user_id: uuid.UUID

class GroupMemberCreate(BaseModel):
    user_id: uuid.UUID

class GroupMemberRead(GroupMemberBase, TimestampMixin, ORMReadMixin): ...
#endregion





# class Message(BaseModel):
#     message: str
