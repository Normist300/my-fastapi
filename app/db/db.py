from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

engine: AsyncEngine = create_async_engine(
    get_settings().postgres_dsn.get_secret_value(),
    pool_pre_ping=True,  # это общая рекомендация SQLAlchemy для прода
    isolation_level="READ COMMITTED",  # refresh() (app\services\auth.py) должен видеть коммит после блокировки
    hide_parameters=True, # скрывает параметры в логах SQLAlchemy, чтобы не логировать пароли и токены
)

async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    expire_on_commit=False,  # официальная рекомендация именно для async-сессий
)
