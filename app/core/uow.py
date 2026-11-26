from abc import ABC, abstractmethod
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Task
from app.repositories.auth import AbstractAuthRepository, SQLAlchemyAuthRepository
from app.repositories.base import AbstractRepository
from app.repositories.group import AbstractGroupRepository, SQLAlchemyGroupRepository
from app.repositories.task import AbstractTaskRepository, SQLAlchemyTaskRepository
from app.repositories.user import AbstractUserRepository, SQLAlchemyUserRepository


class AbstractUnitOfWork(ABC):
    users: AbstractUserRepository
    tasks: AbstractTaskRepository
    group: AbstractGroupRepository
    auth: AbstractAuthRepository

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.rollback()

    @abstractmethod
    async def rollback(self) -> None:
        pass

    @abstractmethod
    async def commit(self) -> None:
        pass


class SQLAlchemyUnitOfWork(AbstractUnitOfWork):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def __aenter__(self) -> Self:
        self.session = self.session_factory(
            close_resets_only=False
        )  # close_resets_only=False нужен, чтобы не забывать открывать async with self.uow: в сервисах
        self.users = SQLAlchemyUserRepository(self.session)
        self.tasks = SQLAlchemyTaskRepository(self.session)
        self.group = SQLAlchemyGroupRepository(self.session)
        self.auth = SQLAlchemyAuthRepository(self.session)
        return self

    # __aexit__ оформлять через try, чтобы точно session.close()
    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            await super().__aexit__(exc_type, exc, tb)  # здесь roolback из абстракции
        finally:
            await self.session.close()

    async def rollback(self) -> None:
        await self.session.rollback()

    async def commit(self) -> None:
        await self.session.commit()
