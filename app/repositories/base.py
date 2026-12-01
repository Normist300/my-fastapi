import uuid
from abc import ABC, abstractmethod

from asyncpg import UniqueViolationError  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.base import Base


def is_unique_violation(exc: IntegrityError, constraint_name: str) -> bool:
    original = exc.orig
    cause = original.__cause__ if original is not None else None
    return (
        isinstance(cause, UniqueViolationError)
        and getattr(cause, "constraint_name", None) == constraint_name
    )


class AbstractRepository[ModelType: Base](ABC):
    @abstractmethod
    async def add_one(self, obj: ModelType) -> ModelType: ...

    @abstractmethod
    async def get_one(self, id: uuid.UUID) -> ModelType | None: ...

    @abstractmethod
    async def find_all(self) -> list[ModelType]: ...

    @abstractmethod
    async def delete(self, id: uuid.UUID) -> None: ...


class SQLAlchemyRepository[ModelType: Base](AbstractRepository[ModelType]):
    model: type[ModelType]

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_one(self, obj: ModelType) -> ModelType:
        self.session.add(obj)
        await self.session.flush()
        return obj

    async def get_one(self, id: uuid.UUID) -> ModelType | None:
        return await self.session.get(self.model, id)

    async def find_all(self) -> list[ModelType]:
        result = await self.session.execute(select(self.model))
        return list(result.scalars().all())

    async def delete(self, id: uuid.UUID) -> None:
        # Всегда удаляется таким способом: найти -> удалить
        obj = await self.session.get(self.model, id)
        if obj is not None:
            await self.session.delete(obj)
