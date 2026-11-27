import uuid
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.exceptions import InvalidToken

ALGORITHM = "HS256"

password_hash = PasswordHash.recommended()
DUMMY_HASH = password_hash.hash("cool-password")


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
        },
        key=settings.secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )


def decode_access_token(access_token: str) -> tuple[uuid.UUID, uuid.UUID]:
    """Проверяет access-токен и возвращает (user_id, session_id)."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            access_token,
            settings.secret_key.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub", "sid"]},
        )
        subject, session_id = payload["sub"], payload["sid"]
        if not isinstance(subject, str) or not isinstance(session_id, str):
            raise InvalidToken()
        return uuid.UUID(subject), uuid.UUID(session_id)
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise InvalidToken() from exc


def hash_refresh_token(token: str) -> bytes:
    return sha256(token.encode()).digest()
