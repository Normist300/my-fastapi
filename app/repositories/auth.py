import uuid
from abc import abstractmethod

from sqlalchemy import select

from app.db.models import AuthSession, RefreshToken
from app.repositories.base import AbstractRepository, SQLAlchemyRepository


class AbstractAuthRepository(AbstractRepository[AuthSession]):
    @abstractmethod
    async def get_for_update(self, session_id: uuid.UUID) -> AuthSession | None:
        """
        Находит сессию по session_id и блокирует её для других транзакций
        """

    @abstractmethod
    async def get_by_refresh_hash_for_update(self, token_hash: bytes) -> AuthSession | None:
        """
        Находит сессию по хэшу refresh-токена и блокирует её для других транзакций
        """

    @abstractmethod
    async def get_refresh(self, token_hash: bytes) -> RefreshToken | None:
        """
        Находит refresh-токен по хэшу
        """

    @abstractmethod
    def add_refresh(self, token: RefreshToken) -> None:
        """
        Добавляет refresh-токен
        """


class SQLAlchemyAuthRepository(
    SQLAlchemyRepository[AuthSession], AbstractAuthRepository
):
    model = AuthSession

    async def get_for_update(self, session_id: uuid.UUID) -> AuthSession | None:
        stmt = select(AuthSession).where(AuthSession.id == session_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_refresh_hash_for_update(self, token_hash: bytes) -> AuthSession | None:
        session_id = (
            select(RefreshToken.session_id)
            .where(RefreshToken.token_hash == token_hash)
            .scalar_subquery()
        )
        stmt = select(AuthSession).where(AuthSession.id == session_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_refresh(self, token_hash: bytes) -> RefreshToken | None:
        return await self.session.get(RefreshToken, token_hash)

    def add_refresh(self, token: RefreshToken) -> None:
        self.session.add(token)
