import secrets
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from app.core.config import get_settings
from app.core.exceptions import InvalidCredentials, InvalidToken, UserInactive
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    decode_access_token,
    hash_refresh_token,
    verify_password,
)
from app.core.uow import AbstractUnitOfWork
from app.db.models import AuthSession, RefreshToken
from app.db.schemas import SessionTokens, AccessToken, UserRead


def _require_active_session(session: AuthSession | None, now: datetime) -> AuthSession:
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise InvalidToken()
    return session


class AuthService:
    def __init__(self, uow: AbstractUnitOfWork) -> None:
        self.uow = uow

    async def login(self, email: str, password: str) -> SessionTokens:
        async with self.uow:
            user = await self.uow.users.get_by_email(email)
            if user is None:
                verify_password(password, DUMMY_HASH)
                raise InvalidCredentials()
            if not verify_password(password, user.hashed_password):
                raise InvalidCredentials()
            if not user.is_active:
                raise UserInactive()
            now = datetime.now(UTC)
            session = await self.uow.auth.add_one(
                AuthSession(
                    user_id=user.id,
                    created_at=now,
                    expires_at=now + timedelta(days=get_settings().session_expire_days),
                )
            )
            tokens = self._issue_tokens(session)
            await self.uow.commit()
            return tokens

    async def refresh(self, refresh_token: str | None) -> SessionTokens:
        if not refresh_token:
            raise InvalidToken()
        refresh_token_hash = hash_refresh_token(refresh_token)
        async with self.uow:
            session = await self.uow.auth.get_by_refresh_hash_for_update(refresh_token_hash)
            now = datetime.now(UTC)
            session = _require_active_session(session, now)
            refresh = await self.uow.auth.get_refresh(refresh_token_hash)
            if refresh is None:
                raise InvalidToken()

            if refresh.used_at is not None:
                # Отзыв сессии должен быть сохранён через commit() до выброса InvalidToken.
                session.revoked_at = now
                await self.uow.commit()
            else:
                user = await self.uow.users.get_one(session.user_id)
                if user is None:
                    raise InvalidToken()
                if not user.is_active:
                    raise UserInactive()

                refresh.used_at = now
                tokens = self._issue_tokens(session)
                await self.uow.commit()
                return tokens

        # Сообщаем о повторном использовании токена только после сохранения отзыва сессии.
        raise InvalidToken()

    async def logout(self, access_token: str | None, refresh_token: str | None) -> None:
        if not access_token and not refresh_token:
            return

        async with self.uow:
            if access_token:
                user_id, session_id = decode_access_token(access_token)
                session = await self.uow.auth.get_for_update(session_id)
                if session is not None and session.user_id != user_id:
                    raise InvalidToken()
            else:
                assert refresh_token is not None
                session = await self.uow.auth.get_by_refresh_hash_for_update(
                    hash_refresh_token(refresh_token)
                )
            if session is not None and session.revoked_at is None:
                session.revoked_at = datetime.now(UTC)
                await self.uow.commit()

    async def get_current_user(self, access_token: str) -> UserRead:
        user_id, session_id = decode_access_token(access_token)
        async with self.uow:
            session = _require_active_session(
                await self.uow.auth.get_one(session_id), datetime.now(UTC)
            )
            if session.user_id != user_id:
                raise InvalidToken()
            user = await self.uow.users.get_one(user_id)
            if user is None:
                raise InvalidToken()
            if not user.is_active:
                raise UserInactive()
            return UserRead.model_validate(user)

    def _issue_tokens(self, session: AuthSession) -> SessionTokens:
        refresh = secrets.token_urlsafe(32)
        self.uow.auth.add_refresh(
            RefreshToken(token_hash=hash_refresh_token(refresh), session_id=session.id)
        )
        return SessionTokens(
            access=AccessToken(access_token=create_access_token(session.user_id, session.id)),
            refresh_token=SecretStr(refresh),
            expires_at=session.expires_at,
        )
