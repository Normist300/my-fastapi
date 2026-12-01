import logging
import uuid

from app.core.exceptions import (
    GroupAccessDenied,
    GroupAlreadyExists,
    GroupMemberAlreadyExists,
    GroupMemberNotFound,
    GroupNotFound,
    UserNotFound,
)
from app.core.uow import AbstractUnitOfWork
from app.db.models.group import Group
from app.db.schemas import GroupCreate, GroupMemberRead, GroupRead, GroupUpdate

logger = logging.getLogger(__name__)


class GroupService:
    def __init__(self, uow: AbstractUnitOfWork) -> None:
        self.uow = uow

    async def _get_group_or_raise(self, group_id: uuid.UUID) -> Group:
        group = await self.uow.group.get_one(group_id)
        if group is None:
            raise GroupNotFound(group_id)
        return group

    async def _get_group_and_ensure_owner(self, user_id: uuid.UUID, group_id: uuid.UUID) -> Group:
        group = await self._get_group_or_raise(group_id)
        if group.owner_id != user_id:
            raise GroupAccessDenied(group_id, user_id)

        return group

    async def create_group(self, owner_id: uuid.UUID, data: GroupCreate) -> GroupRead:
        async with self.uow:
            if await self.uow.group.get_by_name(data.name) is not None:
                raise GroupAlreadyExists(data.name)
            group = Group(**data.model_dump(), owner_id=owner_id)
            await self.uow.group.add_one(group)
            await self.uow.commit()

            logger.info(
                "Group=%s was created by user_id=%s",
                data.name,
                owner_id,
            )

            return GroupRead.model_validate(group)

    async def get_group(self, group_id: uuid.UUID) -> GroupRead:
        async with self.uow:
            group = await self._get_group_or_raise(group_id)
            return GroupRead.model_validate(group)

    async def list_user_groups(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[GroupRead]:
        async with self.uow:
            groups = await self.uow.group.list_for_user(
                user_id, limit=limit, offset=offset
            )
            return [GroupRead.model_validate(group) for group in groups]

    async def list_group_members(
        self, group_id: uuid.UUID, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[GroupMemberRead]:
        async with self.uow:
            group = await self._get_group_or_raise(group_id)
            if group.owner_id != user_id and not await self.uow.group.is_member(
                user_id, group_id
            ):
                raise GroupAccessDenied(group_id, user_id)
            members = await self.uow.group.list_members(
                group_id, limit=limit, offset=offset
            )
            return [GroupMemberRead.model_validate(member) for member in members]

    async def update_group(
        self, owner_id: uuid.UUID, group_id: uuid.UUID, data: GroupUpdate
    ) -> GroupRead:
        async with self.uow:
            group = await self._get_group_and_ensure_owner(owner_id, group_id)
            if (
                "name" in data.model_fields_set
                and data.name != group.name
                and await self.uow.group.get_by_name(data.name) is not None
            ):
                raise GroupAlreadyExists(data.name)

            for field, value in data.model_dump(exclude_unset=True).items():
                setattr(group, field, value)
            await self.uow.group.save_changes(group)
            await self.uow.commit()

            logger.info(
                "Group was updated id=%s, owner=%s",
                group_id,
                owner_id,
            )

            return GroupRead.model_validate(group)

    async def delete_group(self, owner_id: uuid.UUID, group_id: uuid.UUID) -> None:
        async with self.uow:
            await self._get_group_and_ensure_owner(owner_id, group_id)
            await self.uow.group.delete(group_id)
            await self.uow.commit()

            logger.info(
                "Group was deleted id=%s, owner=%s",
                group_id,
                owner_id,
            )

    async def add_member(self, owner_id: uuid.UUID, user_id: uuid.UUID, group_id: uuid.UUID) -> GroupMemberRead:
        async with self.uow:
            await self._get_group_and_ensure_owner(owner_id, group_id)
            if await self.uow.users.get_one(user_id) is None:
                raise UserNotFound(user_id)
            if await self.uow.group.is_member(user_id, group_id):
                raise GroupMemberAlreadyExists(user_id, group_id)
            group_member = await self.uow.group.add_member(user_id, group_id)
            await self.uow.commit()

            logger.info(
                "User is now a member of group | user_id=%s | group_id=%s",
                user_id,
                group_id,
            )

            return GroupMemberRead.model_validate(group_member)

    async def remove_member(self, owner_id: uuid.UUID, user_id: uuid.UUID, group_id: uuid.UUID) -> None:
        async with self.uow:
            await self._get_group_and_ensure_owner(owner_id, group_id)
            if not await self.uow.group.is_member(user_id, group_id):
                raise GroupMemberNotFound(user_id, group_id)
            await self.uow.group.remove_member(user_id, group_id)
            await self.uow.commit()

            logger.info(
                "User removed from group | user_id=%s | group_id=%s",
                user_id,
                group_id,
            )

    async def leave_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> None:
        async with self.uow:
            if not await self.uow.group.is_member(user_id, group_id):
                raise GroupMemberNotFound(user_id, group_id)
            await self.uow.group.remove_member(user_id, group_id)
            await self.uow.commit()

            logger.info(
                "User left group | user_id=%s | group_id=%s",
                user_id,
                group_id,
            )
