from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUserDep, TaskServiceDep
from app.db.schemas import TaskCreate, TaskRead, TaskUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_task(
    data: TaskCreate, user: CurrentUserDep, service: TaskServiceDep
) -> TaskRead:
    return await service.create(user.id, data)


@router.get("/")
async def list_tasks_created_by_user(
    user: CurrentUserDep,
    service: TaskServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskRead]:
    return await service.get_all_task_created_by_user(user.id, limit=limit, offset=offset)


@router.get("/overdue")
async def list_overdue_tasks(
    user: CurrentUserDep,
    service: TaskServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskRead]:
    return await service.list_overdue(user.id, limit=limit, offset=offset)


@router.get("/{task_id}")
async def read_task(
    task_id: UUID, user: CurrentUserDep, service: TaskServiceDep
) -> TaskRead:
    return await service.get(task_id, user.id)


@router.patch("/{task_id}")
async def update_task(
    task_id: UUID, data: TaskUpdate, user: CurrentUserDep, service: TaskServiceDep
) -> TaskRead:
    return await service.update(task_id, user.id, data)


@router.delete("/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_tasks(user: CurrentUserDep, service: TaskServiceDep) -> None:
    await service.delete_all_except_groups_tasks(user.id)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: UUID, user: CurrentUserDep, service: TaskServiceDep
) -> None:
    await service.delete(task_id, user.id)
