import uuid
from abc import abstractmethod

from asyncpg import UniqueViolationError  # type: ignore[import-untyped]
from sqlalchemy import exists, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import GroupAlreadyExists, GroupMemberAlreadyExists
from app.db.models import Group, GroupMember
from app.repositories.base import AbstractRepository, SQLAlchemyRepository


def _is_unique_violation(exc: IntegrityError, constraint_name: str) -> bool:
    cause = exc.orig.__cause__ if exc.orig is not None else None
    return (
        isinstance(cause, UniqueViolationError)
        and getattr(cause, "constraint_name", None) == constraint_name
    )


class AbstractGroupRepository(AbstractRepository[Group]):
    @abstractmethod
    async def save_name(self, group: Group) -> None: ...

    @abstractmethod
    async def is_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> bool: ...

    @abstractmethod
    async def add_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> GroupMember: ...

    @abstractmethod
    async def get_by_name(self, name: str) -> Group | None: ...

    @abstractmethod
    async def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[Group]: ...

    @abstractmethod
    async def list_members(
        self, group_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[GroupMember]: ...

    @abstractmethod
    async def remove_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> None: ...


class SQLAlchemyGroupRepository(SQLAlchemyRepository[Group], AbstractGroupRepository):
    model = Group

    async def add_one(self, obj: Group) -> Group:
        self.session.add(obj)
        await self.save_name(obj)
        return obj

    async def save_name(self, group: Group) -> None:
        name = group.name
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if _is_unique_violation(exc, "ix_task_group_name"):
                raise GroupAlreadyExists(name) from exc
            raise

    async def is_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> bool:
        stmt = select(
            exists().where(
                GroupMember.user_id == user_id,
                GroupMember.group_id == group_id,
            )
        )
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def add_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> GroupMember:
        obj = GroupMember(user_id=user_id, group_id=group_id)
        self.session.add(obj)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if _is_unique_violation(exc, "task_group_member_pkey"):
                raise GroupMemberAlreadyExists(user_id, group_id) from exc
            raise
        return obj

    async def get_by_name(self, name: str) -> Group | None:
        stmt = select(Group).where(Group.name == name)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_user(
        self, user_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[Group]:
        membership_exists = exists().where(
            GroupMember.group_id == Group.id, GroupMember.user_id == user_id
        )
        stmt = (
            select(Group)
            .where(or_(Group.owner_id == user_id, membership_exists))
            .order_by(Group.created_at.desc(), Group.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.scalars(stmt)
        return list(result.all())

    async def list_members(
        self, group_id: uuid.UUID, *, limit: int, offset: int
    ) -> list[GroupMember]:
        stmt = (
            select(GroupMember)
            .where(GroupMember.group_id == group_id)
            .order_by(GroupMember.created_at.desc(), GroupMember.user_id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.scalars(stmt)
        return list(result.all())

    async def remove_member(self, user_id: uuid.UUID, group_id: uuid.UUID) -> None:
        membership = await self.session.get(
            GroupMember,
            {"user_id": user_id, "group_id": group_id},
        )
        if membership is not None:
            await self.session.delete(membership)
