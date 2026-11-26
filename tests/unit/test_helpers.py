import uuid

from app.core.security import decode_access_token
from tests.unit.helpers import make_token


def test_make_token_default_is_accepted() -> None:
    """Токен из make_token декодируется в исходные ID пользователя и сессии."""
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()

    token = make_token(user_id=user_id, session_id=session_id)
    assert decode_access_token(token) == (user_id, session_id)
