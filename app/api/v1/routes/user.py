import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUserDep, GroupServiceDep, UserServiceDep
from app.db.schemas import (
    GroupRead,
    UserPublic,
    UserRead,
    UserRegister,
    UserRegistered,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.post("/", status_code=status.HTTP_201_CREATED)
async def register_user(data: UserRegister, service: UserServiceDep) -> UserRegistered:
    return await service.register(data)


@router.get("/me")
async def read_me(user: CurrentUserDep) -> UserRead:
    return user


@router.get("/me/groups")
async def list_my_groups(
    user: CurrentUserDep,
    service: GroupServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[GroupRead]:
    return await service.list_user_groups(user.id, limit=limit, offset=offset)


@router.get("/{user_id}")
async def get_user_by_id(user_id: uuid.UUID, service: UserServiceDep) -> UserPublic:
    return await service.get(user_id)


@router.patch("/me")
async def update_me(
    user: CurrentUserDep, data: UserUpdate, service: UserServiceDep
) -> UserPublic:
    return await service.update(user.id, data)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user: CurrentUserDep, service: UserServiceDep) -> None:
    await service.delete(user.id)
