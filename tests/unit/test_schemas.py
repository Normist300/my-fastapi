from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.db.schemas import GroupCreate, GroupUpdate, TaskUpdate


def test_ItemUpdate_with_explicitly_title_is_null_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TaskUpdate(title=None)


def test_ItemUpdate_without_explicitly_title_is_unset() -> None:
    assert "title" not in TaskUpdate().model_dump(exclude_unset=True)


def test_group_create_does_not_forward_owner_id_to_orm() -> None:
    data = GroupCreate.model_validate({"name": "Team", "owner_id": str(uuid4())})

    assert data.model_dump() == {"name": "Team"}


def test_group_update_does_not_forward_owner_id_to_orm() -> None:
    data = GroupUpdate.model_validate({"owner_id": str(uuid4())})

    assert data.model_dump(exclude_unset=True) == {}
