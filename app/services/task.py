import logging
import uuid

from app.core.exceptions import (
    GroupAccessDenied,
    GroupNotFound,
    TaskAccessDenied,
    TaskNotFound,
    UserNotFound,
)
from app.core.uow import AbstractUnitOfWork
from app.db.models import Task
from app.db.models.base import get_datetime_utc
from app.db.schemas import TaskCreate, TaskRead, TaskUpdate

logger = logging.getLogger(__name__)


class TaskService:
    def __init__(self, uow: AbstractUnitOfWork) -> None:
        self.uow = uow

    async def _ensure_group_access(
        self, group_id: uuid.UUID | None, user_id: uuid.UUID
    ) -> None:
        if group_id is None:
            return
        group = await self.uow.group.get_one(group_id)
        if group is None:
            raise GroupNotFound(group_id)
        if group.owner_id != user_id and not await self.uow.group.is_member(
            user_id, group_id
        ):
            raise GroupAccessDenied(group_id, user_id)

    async def _validate_assignee(
        self, group_id: uuid.UUID | None, assignee_id: uuid.UUID | None
    ) -> None:
        if assignee_id is None:
            return
        if await self.uow.users.get_one(assignee_id) is None:
            raise UserNotFound(assignee_id)
        await self._ensure_group_access(group_id, assignee_id)

    async def _get_and_check_task_access(
        self, task_id: uuid.UUID, user_id: uuid.UUID
    ) -> Task:
        task = await self.uow.tasks.get_one(task_id)
        if task is None:
            raise TaskNotFound(task_id)
        if task.group_id is None and task.created_by_id != user_id:
            raise TaskAccessDenied(task_id, user_id)
        await self._ensure_group_access(task.group_id, user_id)
        return task
        

    async def create(self, user_id: uuid.UUID, data: TaskCreate) -> TaskRead:
        async with self.uow:
            if await self.uow.users.get_one(user_id) is None:
                raise UserNotFound(user_id)
            await self._ensure_group_access(data.group_id, user_id)
            await self._validate_assignee(data.group_id, data.assignee_id)

            task = Task(
                **data.model_dump(),
                created_by_id=user_id,
            )
            await self.uow.tasks.add_one(task)
            await self.uow.commit()

            logger.info(
                "Task was created id=%s, created_by_id=%s",
                task.id,
                user_id,
            )

            return TaskRead.model_validate(task)

    async def get(self, task_id: uuid.UUID, user_id: uuid.UUID) -> TaskRead:
        async with self.uow:
            task = await self._get_and_check_task_access(task_id, user_id)
            return TaskRead.model_validate(task)

    async def list_task_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[TaskRead]:
        async with self.uow:
            tasks = await self.uow.tasks.list_accessible_created_by_user(
                user_id, limit=limit, offset=offset
            )

            return [TaskRead.model_validate(task) for task in tasks]

    async def list_group_tasks(
        self, group_id: uuid.UUID, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[TaskRead]:
        async with self.uow:
            await self._ensure_group_access(group_id, user_id)
            tasks = await self.uow.tasks.list_by_group(
                group_id, limit=limit, offset=offset
            )
            return [TaskRead.model_validate(task) for task in tasks]

    async def list_overdue(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[TaskRead]:
        async with self.uow:
            tasks = await self.uow.tasks.list_overdue(
                user_id, now=get_datetime_utc(), limit=limit, offset=offset
            )
            return [TaskRead.model_validate(task) for task in tasks]

    async def update(
        self, task_id: uuid.UUID, user_id: uuid.UUID, data: TaskUpdate
    ) -> TaskRead:
        async with self.uow:
            task = await self._get_and_check_task_access(task_id, user_id)

            await self._validate_assignee(task.group_id, data.assignee_id)
            for field, value in data.model_dump(exclude_unset=True).items():
                setattr(task, field, value)
            await self.uow.commit()

            logger.info(
                "Task was updated id=%s, created_by_id=%s",
                task_id,
                user_id,
            )

            return TaskRead.model_validate(task)

    async def delete(self, task_id: uuid.UUID, user_id: uuid.UUID) -> None:
        async with self.uow:
            await self._get_and_check_task_access(task_id, user_id)

            await self.uow.tasks.delete(task_id)
            await self.uow.commit()

            logger.info(
                "Task was deleted id=%s, created_by_id=%s",
                task_id,
                user_id,
            )

    async def delete_all_except_groups_tasks(self, user_id: uuid.UUID) -> None:
        async with self.uow:
            if await self.uow.tasks.count_personal_by_author(user_id) == 0:
                raise TaskNotFound()
            await self.uow.tasks.delete_all_except_groups_tasks(user_id)
            await self.uow.commit()

            logger.info(
                "User was deleted all tasks user_id=%s",
                user_id,
            )
