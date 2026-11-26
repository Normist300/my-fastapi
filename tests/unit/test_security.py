import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.exceptions import InvalidToken
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from tests.unit.helpers import make_token


def test_access_token_round_trip_returns_user_and_session_ids() -> None:
    """Декодирование возвращает исходные ID пользователя и сессии."""
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()

    token = create_access_token(user_id, session_id)

    assert decode_access_token(token) == (user_id, session_id)


def test_garbage_token_is_rejected() -> None:
    """Строка с неверным форматом JWT отклоняется."""
    with pytest.raises(InvalidToken):
        decode_access_token("not-a-token")


def test_token_signed_with_other_key_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Токен, подписанный другим ключом, отклоняется."""
    token = create_access_token(uuid.uuid4(), uuid.uuid4())
    monkeypatch.setattr(
        get_settings(), "secret_key", SecretStr("other-key-" + "x" * 32)
    )

    with pytest.raises(InvalidToken):
        decode_access_token(token)


def test_token_with_not_uuid_sub_is_rejected() -> None:
    """Токен отклоняется, если sub нельзя прочитать как UUID."""
    token = make_token(sub="abc")

    with pytest.raises(InvalidToken):
        decode_access_token(token)


@pytest.mark.parametrize("sid", ["abc", 1, None])
def test_token_with_invalid_sid_is_rejected(sid: object) -> None:
    """Токен с некорректным идентификатором сессии sid отклоняется."""
    with pytest.raises(InvalidToken):
        decode_access_token(make_token(sid=sid))


def test_token_with_expired_time_is_rejected() -> None:
    """Просроченный JWT отклоняется."""
    token = make_token(exp=(datetime.now(UTC) - timedelta(minutes=1)))

    with pytest.raises(InvalidToken):
        decode_access_token(token)


@pytest.mark.parametrize(
    "drop",
    [
        frozenset({"sub"}),
        frozenset({"exp"}),
        frozenset({"sid"}),
    ],
)
def test_token_without_required_claim_is_rejected(drop: frozenset[str]) -> None:
    """Токен без одного из обязательных полей sub, exp или sid отклоняется."""
    token = make_token(drop=drop)

    with pytest.raises(InvalidToken):
        decode_access_token(token)


def test_password_hash_not_equal_password() -> None:
    """Хеш пароля отличается от его исходного текста."""
    password = "test_password"

    assert hash_password(password) != password


def test_password_verify() -> None:
    """Правильный пароль проходит проверку по хешу."""
    password = "test_password"

    hashed_password = hash_password(password)

    assert verify_password(password, hashed_password)


@pytest.mark.parametrize(
    "wrong_password", ["", "Test_password", "test_password ", "123"]
)
def test_verify_password_rejects_wrong_password(wrong_password: str) -> None:
    """Неправильный пароль не проходит проверку по хешу."""
    password = "test_password"

    hashed_password = hash_password(password)
    bool_verify = verify_password(wrong_password, hashed_password)

    assert bool_verify == False


def test_two_equal_hashed_password_not_equal() -> None:
    """Повторное хеширование одного пароля даёт разные хеши."""
    password = "test_password"

    hashed_password_1 = hash_password(password)
    hashed_password_2 = hash_password(password)

    assert hashed_password_1 != hashed_password_2
