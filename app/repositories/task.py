from abc import abstractmethod
import uuid

from sqlalchemy import delete, func, select

from app.db.models import Task
from app.repositories.base import SQLAlchemyRepository, AbstractRepository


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
    async def get_all_created_by_user(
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

    async def get_all_created_by_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> list[Task]:
        stmt = (
            select(Task)
            .where(Task.created_by_id == user_id)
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
