from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.services import task as task_service
from tests.helpers import MakeUser

NOW = datetime(2030, 1, 1, 12, tzinfo=UTC)
BEFORE = (NOW - timedelta(microseconds=1)).isoformat()
AFTER = (NOW + timedelta(microseconds=1)).isoformat()
OVERDUE_PATH = "/tasks/overdue"


@pytest.fixture(autouse=True)
def fix_task_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(task_service, "get_datetime_utc", lambda: NOW)


async def test_overdue_tasks_filter_by_deadline_status_and_owner_before_pagination(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Список просроченных фильтруется по сроку, статусу и владельцу до пагинации."""
    unauthorized = await client.get(OVERDUE_PATH)
    assert unauthorized.status_code == 401, unauthorized.text

    owner = await make_user("owner@example.com")
    other = await make_user("other@example.com")

    task_ids = {}
    for title, due_at, status, headers in (
        ("Earlier", (NOW - timedelta(days=1)).isoformat(), "todo", owner),
        ("Before", BEFORE, "in_progress", owner),
        ("At deadline", NOW.isoformat(), "todo", owner),
        ("After", AFTER, "todo", owner),
        ("Done", BEFORE, "done", owner),
        ("No deadline", None, "todo", owner),
        ("Other owner's task", BEFORE, "todo", other),
    ):
        response = await client.post(
            "/tasks/",
            headers=headers,
            json={"title": title, "due_at": due_at, "status": status},
        )
        assert response.status_code == 201, response.text
        task_ids[title] = response.json()["id"]

    response = await client.get(OVERDUE_PATH, headers=owner)
    assert response.status_code == 200, response.text
    assert [task["id"] for task in response.json()] == [
        task_ids["Earlier"],
        task_ids["Before"],
    ]

    for offset, title in enumerate(("Earlier", "Before")):
        page = await client.get(
            OVERDUE_PATH, headers=owner, params={"limit": 1, "offset": offset}
        )
        assert page.status_code == 200, page.text
        assert [task["id"] for task in page.json()] == [task_ids[title]]


async def test_patch_deadline_preserves_moves_and_clears_it(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """PATCH может сохранить, перенести или очистить срок задачи."""
    headers = await make_user("owner@example.com")
    created = await client.post(
        "/tasks/",
        headers=headers,
        json={"title": "Task", "due_at": "2030-01-01T14:00:00+03:00"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["due_at"] == "2030-01-01T11:00:00Z"
    task_id = created.json()["id"]
    path = f"/tasks/{task_id}"
    overdue = await client.get(OVERDUE_PATH, headers=headers)
    assert overdue.status_code == 200, overdue.text
    assert [task["id"] for task in overdue.json()] == [task_id]

    omitted = await client.patch(path, headers=headers, json={"title": "Renamed"})
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["due_at"] == created.json()["due_at"]

    moved = await client.patch(path, headers=headers, json={"due_at": AFTER})
    assert moved.status_code == 200, moved.text
    assert datetime.fromisoformat(moved.json()["due_at"]) == datetime.fromisoformat(
        AFTER
    )
    assert moved.json()["status"] == "todo"
    overdue = await client.get(OVERDUE_PATH, headers=headers)
    assert overdue.status_code == 200, overdue.text
    assert overdue.json() == []

    cleared = await client.patch(path, headers=headers, json={"due_at": None})
    assert cleared.status_code == 200, cleared.text
    read = await client.get(path, headers=headers)
    assert read.status_code == 200, read.text
    assert read.json()["due_at"] is None


async def test_overdue_group_tasks_require_assignment_and_current_group_access(
    client: AsyncClient, make_user: MakeUser
) -> None:
    """Просроченная задача группы видна исполнителю при доступе к группе."""
    owner = await make_user("owner@example.com")
    member = await make_user("member@example.com")
    outsider = await make_user("outsider@example.com")
    member_profile = await client.get("/users/me", headers=member)
    owner_profile = await client.get("/users/me", headers=owner)
    assert member_profile.status_code == owner_profile.status_code == 200
    member_id = member_profile.json()["id"]
    owner_id = owner_profile.json()["id"]

    group = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    members_path = f"/groups/{group_id}/members"
    added = await client.post(members_path, headers=owner, json={"user_id": member_id})
    assert added.status_code == 201, added.text

    assigned_task_ids = {}
    for assignee_id in (member_id, owner_id, None):
        task = await client.post(
            "/tasks/",
            headers=owner,
            json={
                "title": "Group task",
                "due_at": BEFORE,
                "group_id": group_id,
                "assignee_id": assignee_id,
            },
        )
        assert task.status_code == 201, task.text
        assigned_task_ids[assignee_id] = task.json()["id"]

    for headers, expected_ids in (
        (member, [assigned_task_ids[member_id]]),
        (owner, [assigned_task_ids[owner_id]]),
        (outsider, []),
    ):
        response = await client.get(OVERDUE_PATH, headers=headers)
        assert response.status_code == 200, response.text
        assert [task["id"] for task in response.json()] == expected_ids

    left = await client.delete(f"{members_path}/me", headers=member)
    assert left.status_code == 204, left.text
    response = await client.get(OVERDUE_PATH, headers=member)
    assert response.status_code == 200, response.text
    assert response.json() == []


async def test_group_owner_keeps_overdue_tasks_after_leaving_membership(
    client: AsyncClient, make_user: MakeUser
) -> None:
    owner = await make_user("owner@example.com")
    profile = await client.get("/users/me", headers=owner)
    assert profile.status_code == 200, profile.text
    owner_id = profile.json()["id"]
    group = await client.post("/groups/", headers=owner, json={"name": "Team"})
    assert group.status_code == 201, group.text
    group_id = group.json()["id"]
    members_path = f"/groups/{group_id}/members"
    added = await client.post(members_path, headers=owner, json={"user_id": owner_id})
    assert added.status_code == 201, added.text

    task = await client.post(
        "/tasks/",
        headers=owner,
        json={
            "title": "Owner's task",
            "group_id": group_id,
            "assignee_id": owner_id,
            "due_at": BEFORE,
        },
    )
    assert task.status_code == 201, task.text

    left = await client.delete(f"{members_path}/me", headers=owner)
    assert left.status_code == 204, left.text
    members = await client.get(members_path, headers=owner)
    assert members.status_code == 200, members.text
    assert members.json() == []

    overdue = await client.get(OVERDUE_PATH, headers=owner)
    assert overdue.status_code == 200, overdue.text
    assert [item["id"] for item in overdue.json()] == [task.json()["id"]]
