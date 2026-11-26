from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.db.schemas import GroupCreate, GroupUpdate, TaskCreate, TaskUpdate


def test_ItemUpdate_with_explicitly_title_is_null_is_rejected() -> None:
    """Схема обновления отклоняет явный null в названии задачи."""
    with pytest.raises(ValidationError):
        TaskUpdate(title=None) # type: ignore


def test_ItemUpdate_without_explicitly_title_is_unset() -> None:
    """Пропущенное название отсутствует в данных частичного обновления."""
    assert "title" not in TaskUpdate().model_dump(exclude_unset=True)


@pytest.mark.parametrize("schema", [TaskCreate, TaskUpdate])
@pytest.mark.parametrize(
    "due_at",
    ["2030-01-01T12:00:00", "2030-01-01", 1893499200, "1893499200"],
)
def test_task_due_at_rejects_values_without_explicit_offset(
    schema: type[TaskCreate | TaskUpdate], due_at: str | int
) -> None:
    """Схемы задачи отклоняют сроки без явного смещения часового пояса."""
    with pytest.raises(ValidationError) as exc:
        schema.model_validate({"title": "Task", "due_at": due_at})

    assert exc.value.errors()[0]["loc"] == ("due_at",)


def test_group_create_does_not_forward_owner_id_to_orm() -> None:
    """Схема создания группы игнорирует owner_id из запроса."""
    data = GroupCreate.model_validate({"name": "Team", "owner_id": str(uuid4())})

    assert data.model_dump() == {"name": "Team"}


def test_group_update_does_not_forward_owner_id_to_orm() -> None:
    """Схема обновления группы исключает owner_id из изменений."""
    data = GroupUpdate.model_validate({"owner_id": str(uuid4())})

    assert data.model_dump(exclude_unset=True) == {}
