from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer

from app.core.config import get_settings
from app.core.exceptions import InvalidToken
from app.core.uow import AbstractUnitOfWork, SQLAlchemyUnitOfWork
from app.db.db import async_session_factory
from app.db.schemas import UserRead
from app.services.auth import AuthService
from app.services.group import GroupService
from app.services.task import TaskService
from app.services.user import UserService


def get_uow() -> AbstractUnitOfWork:
    return SQLAlchemyUnitOfWork(async_session_factory)


UoWDep = Annotated[AbstractUnitOfWork, Depends(get_uow)]


def get_user_service(uow: UoWDep) -> UserService:
    return UserService(uow)


def get_task_service(uow: UoWDep) -> TaskService:
    return TaskService(uow)


def get_group_service(uow: UoWDep) -> GroupService:
    return GroupService(uow)


def get_auth_service(uow: UoWDep) -> AuthService:
    return AuthService(uow)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]
TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]
GroupServiceDep = Annotated[GroupService, Depends(get_group_service)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{get_settings().api_v1_prefix}/auth/login", auto_error=False
)
AccessTokenDep = Annotated[str | None, Depends(oauth2_scheme)]


async def get_current_user(token: AccessTokenDep, service: AuthServiceDep) -> UserRead:
    if not token:
        raise InvalidToken()
    return await service.get_current_user(token)


CurrentUserDep = Annotated[UserRead, Depends(get_current_user)]
