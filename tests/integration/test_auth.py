import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.cookies import Morsel, SimpleCookie
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

from app.api.deps import get_uow
from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token
from app.core.uow import AbstractUnitOfWork, SQLAlchemyUnitOfWork
from app.db.models import AuthSession, User
from app.main import app
from app.repositories.auth import SQLAlchemyAuthRepository
from tests.helpers import PASSWORD, AuthHeaders, MakeUser

REFRESH_COOKIE = "refresh_token"


def bearer(access_token: str) -> AuthHeaders:
    return {"Authorization": f"Bearer {access_token}"}


def refresh_cookie_header(token: str) -> dict[str, str]:
    return {"Cookie": f"{REFRESH_COOKIE}={token}"}


def read_set_cookie(response: Response) -> Morsel[str]:
    parsed = SimpleCookie()
    parsed.load(response.headers["set-cookie"])
    cookie = parsed[REFRESH_COOKIE]
    assert cookie["httponly"]
    assert cookie["secure"]
    assert cookie["samesite"].lower() == "lax"
    assert cookie["path"] == f"{get_settings().api_v1_prefix}/auth"
    assert not cookie["domain"]
    return cookie


async def deactivate(uow: AbstractUnitOfWork, email: str) -> None:
    async with uow:
        user = await uow.users.get_by_email(email)
        assert user is not None
        user.is_active = False
        await uow.commit()


async def test_login_token_gives_access_to_own_profile(
    client: AsyncClient,
    make_user: MakeUser,
) -> None:
    """Токен после входа даёт доступ к профилю пользователя."""
    email = "test@examle.com"
    headers = await make_user(email)

    response = await client.get("/users/me", headers=headers)

    assert response.status_code == 200
    assert response.json()["email"] == email


async def test_wrong_password_and_unknown_email_get_same_401(
    client: AsyncClient,
    make_user: MakeUser,
) -> None:
    """Неверный пароль и неизвестный email дают одинаковый ответ 401."""
    email = "test@examle.com"
    unknown_email = "unknown@examle.com"
    await make_user(email)

    wrong_password_response = await client.post(
        "auth/login", data={"username": email, "password": "wrong-password"}
    )
    unknown_email_response = await client.post(
        "auth/login", data={"username": unknown_email, "password": PASSWORD}
    )

    assert (
        wrong_password_response.status_code == unknown_email_response.status_code == 401
    )
    assert wrong_password_response.json() == unknown_email_response.json()
    assert wrong_password_response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    ("password", "expected_status"),
    [
        pytest.param(PASSWORD, 403, id="correct-password"),
        pytest.param("wrong-password", 401, id="wrong-password"),
    ],
)
async def test_inactive_user_learns_about_it_only_with_correct_password(
    client: AsyncClient,
    uow: AbstractUnitOfWork,
    make_user: MakeUser,
    password: str,
    expected_status: int,
) -> None:
    """Для неактивного пользователя вход возвращает 403 лишь с верным паролем."""
    email = "test@examle.com"
    await make_user(email)
    await deactivate(uow, email)

    response = await client.post(
        "/auth/login", data={"username": email, "password": password}
    )

    assert response.status_code == expected_status


async def test_token_of_deactivated_user_stops_working(
    client: AsyncClient,
    uow: AbstractUnitOfWork,
    make_user: MakeUser,
) -> None:
    """После деактивации запрос профиля со старым токеном получает 403."""
    email = "test@examle.com"
    headers = await make_user(email)
    await deactivate(uow, email)

    response = await client.get("/users/me", headers=headers)

    assert response.status_code == 403


async def test_token_of_deleted_user_stops_working(
    client: AsyncClient,
    make_user: MakeUser,
) -> None:
    """После удаления аккаунта запрос со старым токеном получает 401."""
    email = "test@examle.com"
    headers = await make_user(email)
    deleted = await client.delete("/users/me", headers=headers)
    assert deleted.status_code == 204

    response = await client.get("/users/me", headers=headers)

    assert response.status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no-token"),
        pytest.param({"Authorization": "Bearer garbage"}, id="garbage-token"),
    ],
)
async def test_protected_route_rejects_missing_or_bad_token(
    client: AsyncClient,
    headers: AuthHeaders,
) -> None:
    """Запрос профиля без токена или с неверным токеном получает 401."""
    response = await client.get("/users/me", headers=headers)

    assert response.status_code == 401


async def test_refresh_rotates_and_replay_revokes_session(
    client: AsyncClient, make_user: MakeUser, uow: AbstractUnitOfWork
) -> None:
    """Обновление выдаёт новый refresh-токен, а повтор старого отзывает сессию."""
    headers = await make_user("refresh@example.com")
    original_access = headers["Authorization"].removeprefix("Bearer ")
    _, session_id = decode_access_token(original_access)
    original_refresh = client.cookies[REFRESH_COOKIE]

    async with uow:
        session = await uow.auth.get_one(session_id)
        assert session is not None
        assert session.expires_at - session.created_at == timedelta(
            days=get_settings().session_expire_days
        )
        deadline = datetime.now(UTC) + timedelta(minutes=2)
        session.expires_at = deadline
        await uow.commit()

    rotated = await client.post("/auth/refresh")
    assert rotated.status_code == 200
    new_access = rotated.json()["access_token"]
    assert new_access != original_access
    assert decode_access_token(new_access) == decode_access_token(original_access)
    cookie = read_set_cookie(rotated)
    assert 0 < int(cookie["max-age"]) <= 120
    assert cookie.value != original_refresh
    assert cookie.value not in rotated.text
    assert rotated.json().keys() == {"access_token", "token_type"}
    assert (
        await client.get("/users/me", headers=bearer(new_access))
    ).status_code == 200

    async with uow:
        session = await uow.auth.get_one(session_id)
        assert session is not None and session.expires_at == deadline
        original = await uow.auth.get_refresh(
            sha256(original_refresh.encode()).digest()
        )
        current = await uow.auth.get_refresh(sha256(cookie.value.encode()).digest())
        assert original is not None and original.used_at is not None
        assert current is not None and current.used_at is None
        assert original.session_id == current.session_id == session_id

    replay = await client.post(
        "/auth/refresh", headers=refresh_cookie_header(original_refresh)
    )
    assert replay.status_code == 401
    assert replay.headers["WWW-Authenticate"] == "Bearer"
    assert "set-cookie" not in replay.headers
    assert (
        await client.get("/users/me", headers=bearer(new_access))
    ).status_code == 401
    assert (await client.post("/auth/refresh")).status_code == 401


@pytest.mark.parametrize(
    "use_bearer", [True, False], ids=["bearer-only", "cookie-only"]
)
async def test_logout_clears_cookie_and_revokes_only_current_session(
    client: AsyncClient, make_user: MakeUser, use_bearer: bool
) -> None:
    """Выход по Bearer или cookie очищает cookie и отзывает только текущую сессию."""
    email = "multiple-logins@example.com"
    other_session = await make_user(email)
    login = await client.post(
        "/auth/login", data={"username": email, "password": PASSWORD}
    )
    assert login.status_code == 200
    cookie = read_set_cookie(login)
    assert 0 < int(cookie["max-age"]) <= get_settings().session_expire_days * 86400
    assert cookie.value not in login.text
    assert login.json().keys() == {"access_token", "token_type"}
    current_session = bearer(login.json()["access_token"])
    assert (await client.get("/users/me", headers=current_session)).status_code == 200

    request = client.build_request(
        "POST", "/auth/logout", headers=current_session if use_bearer else {}
    )
    if use_bearer:
        request.headers.pop("Cookie", None)
    logged_out = await client.send(request)

    assert logged_out.status_code == 204
    assert logged_out.content == b""
    cleared_cookie = read_set_cookie(logged_out)
    assert cleared_cookie.value == "" and cleared_cookie["max-age"] == "0"
    assert REFRESH_COOKIE not in client.cookies
    assert (await client.get("/users/me", headers=current_session)).status_code == 401
    assert (await client.get("/users/me", headers=other_session)).status_code == 200
    assert (
        await client.post("/auth/refresh", headers=refresh_cookie_header(cookie.value))
    ).status_code == 401


@pytest.mark.parametrize("cookie", [None, "unknown-refresh"], ids=["absent", "unknown"])
async def test_logout_without_known_session_still_clears_cookie(
    client: AsyncClient, cookie: str | None
) -> None:
    headers = refresh_cookie_header(cookie) if cookie is not None else None
    logged_out = await client.post("/auth/logout", headers=headers)

    assert logged_out.status_code == 204, logged_out.text
    cleared_cookie = read_set_cookie(logged_out)
    assert cleared_cookie.value == "" and cleared_cookie["max-age"] == "0"


@pytest.mark.parametrize("expired", [False, True], ids=["invalid", "expired"])
async def test_logout_with_rejected_bearer_keeps_refresh_session(
    client: AsyncClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
    expired: bool,
) -> None:
    session_access = await make_user("logout@example.com")
    session_refresh = client.cookies[REFRESH_COOKIE]
    access_token = "garbage"
    if expired:
        user_id, session_id = decode_access_token(
            session_access["Authorization"].removeprefix("Bearer ")
        )
        with monkeypatch.context() as patch:
            patch.setattr(get_settings(), "access_token_expire_minutes", -1)
            access_token = create_access_token(user_id, session_id)

    denied = await client.post(
        "/auth/logout",
        headers=bearer(access_token) | refresh_cookie_header(session_refresh),
    )

    assert denied.status_code == 401, denied.text
    assert "set-cookie" not in denied.headers
    assert (await client.get("/users/me", headers=session_access)).status_code == 200
    refreshed = await client.post(
        "/auth/refresh", headers=refresh_cookie_header(session_refresh)
    )
    assert refreshed.status_code == 200, refreshed.text


@pytest.mark.parametrize("route", ["login", "refresh", "logout"])
@pytest.mark.parametrize(
    "origin", ["https://untrusted.example", None], ids=["foreign", "missing"]
)
async def test_auth_rejects_untrusted_origin(
    client: AsyncClient, make_user: MakeUser, route: str, origin: str | None
) -> None:
    """Запросы с чужим или отсутствующим Origin отклоняются без отзыва сессии."""
    email = "origin@example.com"
    access = await make_user(email)
    request = client.build_request(
        "POST",
        f"/auth/{route}",
        headers=access,
        data={"username": email, "password": PASSWORD} if route == "login" else None,
    )
    if origin is None:
        del request.headers["Origin"]
    else:
        request.headers["Origin"] = origin

    denied = await client.send(request)

    assert denied.status_code == 403
    assert "set-cookie" not in denied.headers
    assert (await client.get("/users/me", headers=access)).status_code == 200
    assert (await client.post("/auth/refresh")).status_code == 200


@pytest.mark.parametrize("cookie", ["", "unknown-refresh"], ids=["missing", "unknown"])
async def test_refresh_requires_a_known_cookie(
    client: AsyncClient, cookie: str
) -> None:
    """Обновление с пустым или неизвестным refresh-токеном возвращает 401."""
    response = await client.post("/auth/refresh", headers=refresh_cookie_header(cookie))
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


async def test_expired_session_rejects_refresh_and_unexpired_access(
    client: AsyncClient, make_user: MakeUser, uow: AbstractUnitOfWork
) -> None:
    """Истечение сессии блокирует обновление и доступ с ещё действующим JWT."""
    headers = await make_user("expired@example.com")
    _, session_id = decode_access_token(
        headers["Authorization"].removeprefix("Bearer ")
    )
    async with uow:
        session = await uow.auth.get_one(session_id)
        assert session is not None
        session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await uow.commit()

    assert (await client.post("/auth/refresh")).status_code == 401
    assert (await client.get("/users/me", headers=headers)).status_code == 401


async def test_refresh_rejects_inactive_user(
    client: AsyncClient, make_user: MakeUser, uow: AbstractUnitOfWork
) -> None:
    """Попытка обновления токена неактивного пользователя возвращает 403."""
    email = "inactive-refresh@example.com"
    await make_user(email)
    await deactivate(uow, email)

    response = await client.post("/auth/refresh")
    assert response.status_code == 403
    assert "set-cookie" not in response.headers


async def test_access_rejects_session_of_another_user(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Токен с идентификатором чужой сессии отклоняется."""
    first = await make_user("first-session@example.com")
    second = await make_user("second-session@example.com")
    first_id, _ = decode_access_token(first["Authorization"].removeprefix("Bearer "))
    _, other_sid = decode_access_token(second["Authorization"].removeprefix("Bearer "))

    mixed_token = create_access_token(first_id, other_sid)

    assert (
        await client.get("/users/me", headers=bearer(mixed_token))
    ).status_code == 401


@pytest.mark.parametrize("competitor", ["refresh", "logout"], ids=["replay", "logout"])
async def test_refresh_serializes_with_competing_auth_request(
    client: AsyncClient,
    make_user: MakeUser,
    engine: AsyncEngine,
    connection: AsyncConnection,
    monkeypatch: pytest.MonkeyPatch,
    competitor: str,
) -> None:
    """Второй запрос refresh или logout ждёт снятия блокировки сессии."""
    email = f"refresh-race-{uuid4()}@example.com"
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setitem(
        app.dependency_overrides, get_uow, lambda: SQLAlchemyUnitOfWork(session_factory)
    )

    loop = asyncio.get_running_loop()
    first_lookup_pid: asyncio.Future[int] = loop.create_future()
    second_lookup_pid: asyncio.Future[int] = loop.create_future()
    first_can_continue = asyncio.Event()
    second_lookup_finished = asyncio.Event()
    lock_by_refresh_hash = SQLAlchemyAuthRepository.get_by_refresh_hash_for_update
    get_for_update = SQLAlchemyAuthRepository.get_for_update

    async def synchronize_lookup(
        session: AsyncSession, lookup: Callable[[], Awaitable[AuthSession | None]]
    ) -> AuthSession | None:
        pid = await session.scalar(func.pg_backend_pid())
        assert isinstance(pid, int)
        if not first_lookup_pid.done():
            auth_session = await lookup()
            first_lookup_pid.set_result(pid)
            await first_can_continue.wait()
            return auth_session

        second_lookup_pid.set_result(pid)
        auth_session = await lookup()
        second_lookup_finished.set()
        return auth_session

    async def synchronize_refresh_lookup(
        self: SQLAlchemyAuthRepository, token_hash: bytes
    ) -> AuthSession | None:
        return await synchronize_lookup(
            self.session, lambda: lock_by_refresh_hash(self, token_hash)
        )

    async def synchronize_logout_lookup(
        self: SQLAlchemyAuthRepository, session_id: UUID
    ) -> AuthSession | None:
        return await synchronize_lookup(
            self.session, lambda: get_for_update(self, session_id)
        )

    monkeypatch.setattr(
        SQLAlchemyAuthRepository,
        "get_by_refresh_hash_for_update",
        synchronize_refresh_lookup,
    )
    monkeypatch.setattr(
        SQLAlchemyAuthRepository, "get_for_update", synchronize_logout_lookup
    )

    try:
        old_access = await make_user(email)
        headers = refresh_cookie_header(client.cookies[REFRESH_COOKIE])
        async with asyncio.timeout(10), asyncio.TaskGroup() as group:
            first = group.create_task(client.post("/auth/refresh", headers=headers))
            first_pid = await first_lookup_pid
            second = group.create_task(
                client.post(f"/auth/{competitor}", headers=headers | old_access)
            )
            second_pid = await second_lookup_pid
            assert first_pid != second_pid

            # Observe the lock while the second request is still reading the session.
            blockers = select(func.pg_blocking_pids(second_pid))
            while not second_lookup_finished.is_set():
                if first_pid in (await connection.execute(blockers)).scalar_one():
                    break
                await asyncio.sleep(0.01)
            assert not second_lookup_finished.is_set(), (
                "the competing session read completed without waiting for the lock"
            )
            first_can_continue.set()

        refreshed = first.result()
        competed = second.result()
        assert refreshed.status_code == 200, refreshed.text
        expected_status = 401 if competitor == "refresh" else 204
        assert competed.status_code == expected_status, competed.text

        new_access = bearer(refreshed.json()["access_token"])
        for access in (old_access, new_access):
            response = await client.get("/users/me", headers=access)
            assert response.status_code == 401, response.text
    finally:
        # These UoWs commit outside the test fixture's rollback transaction.
        async with session_factory.begin() as session:
            await session.execute(delete(User).where(User.email == email))
