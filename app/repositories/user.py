import uuid
from abc import abstractmethod

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import UserAlreadyExistsRepo
from app.db.models import User
from app.repositories.base import (
    AbstractRepository,
    SQLAlchemyRepository,
    is_unique_violation,
)


class AbstractUserRepository(AbstractRepository[User]):
    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def get_one_for_update(self, user_id: uuid.UUID) -> User | None: ...


class SQLAlchemyUserRepository(SQLAlchemyRepository[User], AbstractUserRepository):
    model = User

    async def add_one(self, obj: User) -> User:
        try:
            return await super().add_one(obj)
        except IntegrityError as exc:
            if is_unique_violation(exc, "ix_user_email"):
                raise UserAlreadyExistsRepo(obj.email) from exc
            raise

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_one_for_update(self, user_id: uuid.UUID) -> User | None:
        # with_for_update блокирует другие SQL-запросы (например для безопасного удаления)
        stmt = select(User).where(User.id == user_id).with_for_update()
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
