import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import Base, IDMixin


class AuthSession(Base, IDMixin):
    """Сессия авторизации пользователя"""
    __tablename__ = "auth_session"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # срок сессии
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # дата отзыва сессии (обычно None, если сессия не отозвана)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshToken(Base):
    __tablename__ = "refresh_token"

    token_hash: Mapped[bytes] = mapped_column(
        LargeBinary(32), primary_key=True, info={"secret": True}
    ) # LargeBinary(32) не ограничивает длину в бд
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_session.id", ondelete="CASCADE"), index=True
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
