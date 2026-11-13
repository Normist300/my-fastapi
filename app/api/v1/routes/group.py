from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    CurrentUserDep,
    GroupServiceDep,
    TaskServiceDep,
    get_current_user,
)
from app.db.schemas import (
    GroupCreate,
    GroupMemberCreate,
    GroupMemberRead,
    GroupRead,
    GroupUpdate,
    TaskRead,
)

router = APIRouter(prefix="/groups", tags=["groups"])


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_group(
    data: GroupCreate, user: CurrentUserDep, service: GroupServiceDep
) -> GroupRead:
    return await service.create_group(user.id, data)


@router.get("/{group_id}", dependencies=[Depends(get_current_user)])
async def read_group(group_id: UUID, service: GroupServiceDep) -> GroupRead:
    return await service.get_group(group_id)


@router.patch("/{group_id}")
async def update_group(
    group_id: UUID, data: GroupUpdate, user: CurrentUserDep, service: GroupServiceDep
) -> GroupRead:
    return await service.update_group(user.id, group_id, data)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    group_id: UUID, user: CurrentUserDep, service: GroupServiceDep
) -> None:
    await service.delete_group(user.id, group_id)


@router.get("/{group_id}/tasks")
async def list_group_tasks(
    group_id: UUID,
    user: CurrentUserDep,
    service: TaskServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskRead]:
    return await service.list_group_tasks(group_id, user.id, limit=limit, offset=offset)


@router.get("/{group_id}/members")
async def list_group_members(
    group_id: UUID,
    user: CurrentUserDep,
    service: GroupServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[GroupMemberRead]:
    return await service.list_group_members(group_id, user.id, limit=limit, offset=offset)


@router.post("/{group_id}/members", status_code=status.HTTP_201_CREATED)
async def add_group_member(
    group_id: UUID,
    data: GroupMemberCreate,
    user: CurrentUserDep,
    service: GroupServiceDep,
) -> GroupMemberRead:
    return await service.add_member(user.id, data.user_id, group_id)


@router.delete("/{group_id}/members/me", status_code=status.HTTP_204_NO_CONTENT)
async def leave_group(
    group_id: UUID, user: CurrentUserDep, service: GroupServiceDep
) -> None:
    await service.leave_member(user.id, group_id)


@router.delete(
    "/{group_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_group_member(
    group_id: UUID, member_id: UUID, user: CurrentUserDep, service: GroupServiceDep
) -> None:
    await service.remove_member(user.id, member_id, group_id)
