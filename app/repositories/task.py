import uuid
from abc import abstractmethod
from datetime import datetime

from sqlalchemy import and_, delete, exists, func, or_, select

from app.db.enums import TaskStatus
from app.db.models import Group, GroupMember, Task
from app.repositories.base import AbstractRepository, SQLAlchemyRepository


class AbstractTaskRepository(AbstractRepository[Task]):
    @abstractmethod
    async def get_all_personal_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[Task]: ...

    @abstractmethod
    async def list_accessible_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[Task]: ...

    @abstractmethod
    async def count_personal_by_author(self, user_id: uuid.UUID) -> int: ...

    @abstractmethod
    async def list_by_group(
        self, group_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[Task]: ...

    @abstractmethod
    async def list_overdue(
        self, user_id: uuid.UUID, *, now: datetime, limit: int, offset: int
    ) -> list[Task]: ...

    @abstractmethod
    async def delete_all_except_groups_tasks(self, user_id: uuid.UUID) -> None: ...


class SQLAlchemyTaskRepository(SQLAlchemyRepository[Task], AbstractTaskRepository):
    model = Task

    async def get_all_personal_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[Task]:
        stmt = (
            select(Task)
            .where(Task.created_by_id == user_id, Task.group_id.is_(None))
            .order_by(Task.created_at.desc(), Task.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_accessible_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[Task]:
        membership_exists = exists().where(
            GroupMember.group_id == Group.id,
            GroupMember.user_id == user_id,
        )
        accessible_group_exists = exists().where(
            Group.id == Task.group_id,
            or_(Group.owner_id == user_id, membership_exists),
        )
        stmt = (
            select(Task)
            .where(
                Task.created_by_id == user_id,
                or_(Task.group_id.is_(None), accessible_group_exists),
            )
            .order_by(Task.created_at.desc(), Task.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_by_group(
        self, group_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[Task]:
        stmt = (
            select(Task)
            .where(Task.group_id == group_id)
            .order_by(Task.created_at.desc(), Task.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.scalars(stmt)
        return list(result.all())

    async def list_overdue(
        self, user_id: uuid.UUID, *, now: datetime, limit: int, offset: int
    ) -> list[Task]:
        membership_exists = exists().where(
            GroupMember.group_id == Group.id,
            GroupMember.user_id == user_id,
        )
        accessible_group_exists = exists().where(
            Group.id == Task.group_id,
            or_(Group.owner_id == user_id, membership_exists),
        )
        stmt = (
            select(Task)
            .where(
                Task.status.in_((TaskStatus.TODO, TaskStatus.IN_PROGRESS)),
                Task.due_at.is_not(None),
                Task.due_at < now,
                or_(
                    and_(Task.group_id.is_(None), Task.created_by_id == user_id),
                    and_(Task.assignee_id == user_id, accessible_group_exists),
                ),
            )
            .order_by(Task.due_at, Task.id)
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.scalars(stmt)
        return list(result.all())

    async def count_personal_by_author(self, user_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Task)
            .where(Task.created_by_id == user_id, Task.group_id.is_(None))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def delete_all_except_groups_tasks(self, user_id: uuid.UUID) -> None:
        stmt = delete(Task).where(
            Task.created_by_id == user_id,
            Task.group_id.is_(None),
        )
        await self.session.execute(stmt)
