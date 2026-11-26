from functools import lru_cache

from pydantic import AnyHttpUrl, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # .env
    postgres_dsn: SecretStr
    secret_key: SecretStr
    # config
    app_name: str = "my-fastapi"
    debug: bool = False # меняем на True в .env
    api_v1_prefix: str = "/api/v1"
    access_token_expire_minutes: PositiveInt = 10
    session_expire_days: PositiveInt = 30
    trusted_frontend_origin: AnyHttpUrl = AnyHttpUrl("https://localhost")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore
