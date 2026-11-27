import asyncio
from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.deps import get_uow
from app.core.uow import SQLAlchemyUnitOfWork
from app.db.models import Group, GroupMember, User
from app.main import app
from app.repositories.group import SQLAlchemyGroupRepository
from tests.helpers import MakeUser


@pytest.fixture
async def group_race_db(
    client: AsyncClient, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[tuple[async_sessionmaker[AsyncSession], str]]:
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    email = f"group-race-{uuid4()}@example.com"
    with monkeypatch.context() as patch:
        patch.setitem(
            app.dependency_overrides,
            get_uow,
            lambda: SQLAlchemyUnitOfWork(session_factory),
        )
        try:
            yield session_factory, email
        finally:
            # The API committed outside the fixture transaction. The owner's
            # groups, memberships and sessions are deleted by cascade.
            async with session_factory.begin() as session:
                await session.execute(delete(User).where(User.email == email))


@pytest.mark.parametrize(
    "methods",
    [
        pytest.param(("POST", "POST"), id="create-create"),
        pytest.param(("PATCH", "PATCH"), id="rename-rename"),
        pytest.param(("POST", "PATCH"), id="create-rename"),
    ],
)
async def test_concurrent_group_name_writes_return_conflict(
    client: AsyncClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
    group_race_db: tuple[async_sessionmaker[AsyncSession], str],
    methods: tuple[str, str],
) -> None:
    session_factory, email = group_race_db
    headers = await make_user(email)
    name = f"Shared {uuid4()}"
    paths: list[str] = []
    old_names: dict[str, str] = {}
    for method in methods:
        if method == "POST":
            paths.append("/groups/")
        else:
            old_name = f"Before {uuid4()}"
            group = await client.post(
                "/groups/", headers=headers, json={"name": old_name}
            )
            assert group.status_code == 201, group.text
            path = f"/groups/{group.json()['id']}"
            old_names[path] = old_name
            paths.append(path)

    barrier = asyncio.Barrier(2)
    original_get_by_name = SQLAlchemyGroupRepository.get_by_name

    async def get_by_name_after_both_checks(
        self: SQLAlchemyGroupRepository, name_to_find: str
    ) -> Group | None:
        group = await original_get_by_name(self, name_to_find)
        if name_to_find == name:
            assert group is None
            await barrier.wait()
        return group

    monkeypatch.setattr(
        SQLAlchemyGroupRepository, "get_by_name", get_by_name_after_both_checks
    )
    async with asyncio.timeout(15), asyncio.TaskGroup() as requests:
        pending = [
            requests.create_task(
                client.request(method, path, headers=headers, json={"name": name})
            )
            for method, path in zip(methods, paths, strict=True)
        ]

    responses = [request.result() for request in pending]
    assert [response.status_code for response in responses].count(409) == 1
    for method, path, response in zip(methods, paths, responses, strict=True):
        if response.status_code == 409:
            if method == "PATCH":
                unchanged = await client.get(path, headers=headers)
                assert unchanged.status_code == 200, unchanged.text
                assert unchanged.json()["name"] == old_names[path]
        else:
            assert response.status_code == (201 if method == "POST" else 200), (
                response.text
            )
            assert response.json()["name"] == name

    async with session_factory() as session:
        group_ids = (
            await session.scalars(select(Group.id).where(Group.name == name))
        ).all()
    successful = next(response for response in responses if response.is_success)
    assert [str(group_id) for group_id in group_ids] == [successful.json()["id"]]


async def test_concurrent_group_member_additions_return_conflict(
    client: AsyncClient,
    make_user: MakeUser,
    monkeypatch: pytest.MonkeyPatch,
    group_race_db: tuple[async_sessionmaker[AsyncSession], str],
) -> None:
    session_factory, email = group_race_db
    headers = await make_user(email)
    profile = await client.get("/users/me", headers=headers)
    assert profile.status_code == 200, profile.text
    owner_id = UUID(profile.json()["id"])
    created = await client.post(
        "/groups/", headers=headers, json={"name": f"Team {uuid4()}"}
    )
    assert created.status_code == 201, created.text
    target_group_id = UUID(created.json()["id"])

    barrier = asyncio.Barrier(2)
    original_is_member = SQLAlchemyGroupRepository.is_member

    async def is_member_after_both_checks(
        self: SQLAlchemyGroupRepository, user_id: UUID, group_id: UUID
    ) -> bool:
        is_member = await original_is_member(self, user_id, group_id)
        if user_id == owner_id and group_id == target_group_id:
            assert not is_member
            await barrier.wait()
        return is_member

    monkeypatch.setattr(
        SQLAlchemyGroupRepository, "is_member", is_member_after_both_checks
    )
    path = f"/groups/{target_group_id}/members"
    body = {"user_id": str(owner_id)}
    async with asyncio.timeout(15), asyncio.TaskGroup() as requests:
        first = requests.create_task(client.post(path, headers=headers, json=body))
        second = requests.create_task(client.post(path, headers=headers, json=body))

    assert sorted([first.result().status_code, second.result().status_code]) == [
        201,
        409,
    ]
    async with session_factory() as session:
        member_ids = (
            await session.scalars(
                select(GroupMember.user_id).where(
                    GroupMember.group_id == target_group_id
                )
            )
        ).all()
    assert member_ids == [owner_id]


async def test_group_name_conflicts_and_unchanged_name(
    client: AsyncClient, make_user: MakeUser
) -> None:
    owner = await make_user("owner@example.com")
    first = await client.post("/groups/", headers=owner, json={"name": "First"})
    second = await client.post("/groups/", headers=owner, json={"name": "Second"})
    assert first.status_code == second.status_code == 201
    path = f"/groups/{second.json()['id']}"

    duplicate = await client.post("/groups/", headers=owner, json={"name": "First"})
    conflict = await client.patch(path, headers=owner, json={"name": "First"})
    assert duplicate.status_code == conflict.status_code == 409

    for patch in ({}, {"name": "Second"}):
        saved = await client.patch(path, headers=owner, json=patch)
        assert saved.status_code == 200, saved.text
        assert saved.json()["name"] == "Second"

    missing = await client.patch(
        f"/groups/{uuid4()}", headers=owner, json={"name": "Second"}
    )
    assert missing.status_code == 404


async def test_group_member_addition_rejects_duplicate_and_unknown_user(
    client: AsyncClient, make_user: MakeUser
) -> None:
    owner = await make_user("owner@example.com")
    member = await make_user("member@example.com")
    profile = await client.get("/users/me", headers=member)
    assert profile.status_code == 200, profile.text
    created = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert created.status_code == 201, created.text
    path = f"/groups/{created.json()['id']}/members"
    body = {"user_id": profile.json()["id"]}

    forbidden = await client.post(path, headers=member, json=body)
    assert forbidden.status_code == 403
    missing = await client.post(path, headers=owner, json={"user_id": str(uuid4())})
    assert missing.status_code == 404
    added = await client.post(path, headers=owner, json=body)
    assert added.status_code == 201, added.text
    duplicate = await client.post(path, headers=owner, json=body)
    assert duplicate.status_code == 409


@pytest.mark.parametrize("is_member", [False, True], ids=["outsider", "member"])
async def test_non_owner_cannot_update_group_and_name_stays_unchanged(
    client: AsyncClient, make_user: MakeUser, is_member: bool
) -> None:
    """Попытка переименования без прав владельца даёт 403 и сохраняет имя."""
    owner = await make_user("owner@example.com")
    non_owner = await make_user("non-owner@example.com")
    group = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert group.status_code == 201, group.text
    path = f"/groups/{group.json()['id']}"
    if is_member:
        profile = await client.get("/users/me", headers=non_owner)
        assert profile.status_code == 200, profile.text
        added = await client.post(
            f"{path}/members", headers=owner, json={"user_id": profile.json()["id"]}
        )
        assert added.status_code == 201, added.text

    denied = await client.patch(path, headers=non_owner, json={"name": "Changed"})

    assert denied.status_code == 403, denied.text
    persisted = await client.get(path, headers=owner)
    assert persisted.status_code == 200, persisted.text
    assert persisted.json()["name"] == "Team"


async def test_membership_grants_and_leaving_revokes_group_task_access(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Членство открывает доступ к участникам и задачам, а выход закрывает его."""
    owner = await make_user("owner@example.com")
    member = await make_user("member@example.com")
    profile = await client.get("/users/me", headers=member)
    assert profile.status_code == 200
    member_id = profile.json()["id"]

    created = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert created.status_code == 201, created.text
    group_path = f"/groups/{created.json()['id']}"
    task = await client.post(
        "/tasks/",
        headers=owner,
        json={"title": "Group task", "group_id": created.json()["id"]},
    )
    assert task.status_code == 201, task.text
    task_path = f"/tasks/{task.json()['id']}"
    members_path = f"{group_path}/members"
    tasks_path = f"{group_path}/tasks"

    card = await client.get(group_path, headers=member)
    assert card.status_code == 200
    assert card.json()["name"] == "Team"
    assert (await client.get(task_path, headers=member)).status_code == 403
    assert (await client.get(members_path, headers=member)).status_code == 403
    assert (await client.get(tasks_path, headers=member)).status_code == 403
    added = await client.post(members_path, headers=owner, json={"user_id": member_id})
    assert added.status_code == 201, added.text
    assert added.json()["user_id"] == member_id
    assert (await client.get(task_path, headers=member)).status_code == 200
    members = await client.get(members_path, headers=member)
    assert members.status_code == 200
    assert [entry["user_id"] for entry in members.json()] == [member_id]
    tasks = await client.get(tasks_path, headers=member)
    assert tasks.status_code == 200
    assert [entry["id"] for entry in tasks.json()] == [task.json()["id"]]

    left = await client.delete(f"{group_path}/members/me", headers=member)
    assert left.status_code == 204, left.text
    assert (await client.get(task_path, headers=member)).status_code == 403
    assert (await client.get(members_path, headers=member)).status_code == 403
    assert (await client.get(tasks_path, headers=member)).status_code == 403


async def test_created_tasks_list_filters_author_and_group_access_before_pagination(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Список задач автора учитывает его текущее членство в группе."""
    owner = await make_user("owner@example.com")
    member = await make_user("member@example.com")
    profile = await client.get("/users/me", headers=member)
    assert profile.status_code == 200, profile.text
    member_id = profile.json()["id"]

    group = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    members_path = f"/groups/{group_id}/members"
    added = await client.post(members_path, headers=owner, json={"user_id": member_id})
    assert added.status_code == 201, added.text

    personal = await client.post("/tasks/", headers=member, json={"title": "Personal"})
    assert personal.status_code == 201, personal.text
    own_group_task = await client.post(
        "/tasks/",
        headers=member,
        json={"title": "Own group task", "group_id": group_id},
    )
    assert own_group_task.status_code == 201, own_group_task.text
    assigned_task = await client.post(
        "/tasks/",
        headers=owner,
        json={
            "title": "Assigned by owner",
            "group_id": group_id,
            "assignee_id": member_id,
        },
    )
    assert assigned_task.status_code == 201, assigned_task.text
    personal_id = personal.json()["id"]
    own_group_task_id = own_group_task.json()["id"]

    before_leaving = await client.get("/tasks/", headers=member)
    assert before_leaving.status_code == 200, before_leaving.text
    assert [task["id"] for task in before_leaving.json()] == [
        own_group_task_id,
        personal_id,
    ]

    second = await client.get(
        "/tasks/", headers=member, params={"limit": 1, "offset": 1}
    )
    assert second.status_code == 200, second.text
    assert [task["id"] for task in second.json()] == [personal_id]

    owner_tasks = await client.get("/tasks/", headers=owner)
    assert owner_tasks.status_code == 200, owner_tasks.text
    assert [task["id"] for task in owner_tasks.json()] == [assigned_task.json()["id"]]

    left = await client.delete(f"{members_path}/me", headers=member)
    assert left.status_code == 204, left.text
    first_after_leaving = await client.get(
        "/tasks/", headers=member, params={"limit": 1}
    )
    assert first_after_leaving.status_code == 200, first_after_leaving.text
    assert [task["id"] for task in first_after_leaving.json()] == [personal_id]


async def test_bulk_task_deletion_keeps_group_tasks(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Массовое удаление личных задач сохраняет задачи группы."""
    owner = await make_user("owner@example.com")
    group = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert group.status_code == 201, group.text
    group_task = await client.post(
        "/tasks/",
        headers=owner,
        json={"title": "Group task", "group_id": group.json()["id"]},
    )
    assert group_task.status_code == 201, group_task.text
    personal = await client.post("/tasks/", headers=owner, json={"title": "Personal"})
    assert personal.status_code == 201, personal.text

    deleted = await client.delete("/tasks/", headers=owner)
    assert deleted.status_code == 204, deleted.text
    personal_path = f"/tasks/{personal.json()['id']}"
    group_task_path = f"/tasks/{group_task.json()['id']}"
    assert (await client.get(personal_path, headers=owner)).status_code == 404
    assert (await client.get(group_task_path, headers=owner)).status_code == 200


async def test_my_groups_includes_owned_and_joined_groups_only(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """В списке только группы, которыми пользователь владеет или в которых состоит."""
    user = await make_user("user@example.com")
    other = await make_user("other@example.com")
    profile = await client.get("/users/me", headers=user)
    assert profile.status_code == 200
    user_id = profile.json()["id"]

    owned = await client.post("/groups/", headers=user, json={"name": "Owned"})
    joined = await client.post("/groups/", headers=other, json={"name": "Joined"})
    unrelated = await client.post("/groups/", headers=other, json={"name": "Unrelated"})
    for response in (owned, joined, unrelated):
        assert response.status_code == 201, response.text
    joined_id = joined.json()["id"]
    added = await client.post(
        f"/groups/{joined_id}/members", headers=other, json={"user_id": user_id}
    )
    assert added.status_code == 201, added.text

    response = await client.get("/users/me/groups", headers=user)
    assert response.status_code == 200
    group_ids = [group["id"] for group in response.json()]
    assert sorted(group_ids) == sorted([owned.json()["id"], joined_id])

    for offset, group_id in enumerate(group_ids):
        page = await client.get(
            "/users/me/groups", headers=user, params={"limit": 1, "offset": offset}
        )
        assert page.status_code == 200, page.text
        assert [group["id"] for group in page.json()] == [group_id]


async def test_group_members_list_filters_by_group_and_paginates(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Список участников фильтруется по группе до пагинации."""
    owner = await make_user("owner@example.com")
    groups = []
    for name in ("Team", "Other"):
        response = await client.post("/groups/", headers=owner, json={"name": name})
        assert response.status_code == 201, response.text
        groups.append(response.json()["id"])
    group_id, other_group_id = groups

    member_ids = []
    for email, target in (
        ("first@example.com", group_id),
        ("second@example.com", group_id),
        ("other@example.com", other_group_id),
    ):
        headers = await make_user(email)
        profile = await client.get("/users/me", headers=headers)
        assert profile.status_code == 200, profile.text
        member_id = profile.json()["id"]
        added = await client.post(
            f"/groups/{target}/members", headers=owner, json={"user_id": member_id}
        )
        assert added.status_code == 201, added.text
        member_ids.append(member_id)

    path = f"/groups/{group_id}/members"
    response = await client.get(path, headers=owner)
    assert response.status_code == 200, response.text
    returned_ids = [member["user_id"] for member in response.json()]
    assert sorted(returned_ids) == sorted(member_ids[:2])

    for offset, member_id in enumerate(returned_ids):
        page = await client.get(
            path, headers=owner, params={"limit": 1, "offset": offset}
        )
        assert page.status_code == 200, page.text
        assert [member["user_id"] for member in page.json()] == [member_id]


async def test_group_tasks_list_excludes_other_group_and_personal_tasks(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """На страницах списка задач видны только задачи выбранной группы."""
    owner = await make_user("owner@example.com")
    groups = []
    for name in ("Team", "Other"):
        response = await client.post("/groups/", headers=owner, json={"name": name})
        assert response.status_code == 201, response.text
        groups.append(response.json()["id"])
    group_id, other_group_id = groups

    task_ids = []
    for title, target in (
        ("First", group_id),
        ("Second", group_id),
        ("Other group", other_group_id),
        ("Personal", None),
    ):
        created = await client.post(
            "/tasks/", headers=owner, json={"title": title, "group_id": target}
        )
        assert created.status_code == 201, created.text
        task_ids.append(created.json()["id"])

    path = f"/groups/{group_id}/tasks"
    response = await client.get(path, headers=owner)
    assert response.status_code == 200, response.text
    returned_ids = [task["id"] for task in response.json()]
    assert sorted(returned_ids) == sorted(task_ids[:2])

    for offset, task_id in enumerate(returned_ids):
        page = await client.get(
            path, headers=owner, params={"limit": 1, "offset": offset}
        )
        assert page.status_code == 200, page.text
        assert [task["id"] for task in page.json()] == [task_id]


@pytest.mark.parametrize("resource", ["members", "tasks"])
async def test_list_for_unknown_group_returns_404(
    client: AsyncClient, make_user: MakeUser, resource: str
) -> None:
    """Списки участников и задач несуществующей группы возвращают 404."""
    headers = await make_user("user@example.com")
    response = await client.get(f"/groups/{uuid4()}/{resource}", headers=headers)
    assert response.status_code == 404, response.text
