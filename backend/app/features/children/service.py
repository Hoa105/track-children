"""Child profile access rules and transaction boundaries."""

from uuid import UUID

from . import repository
from .entities import ChildProfile

SCOPES = ("growth", "assessment", "vaccination", "teething", "diary", "activities")


class ChildNotFound(Exception):
    """The requested active profile does not exist."""


class ChildNotOwned(Exception):
    """Only the owner can delete a profile."""


def list_children(user_id: UUID, transaction_factory, *, repo=repository):
    with transaction_factory() as db:
        rows = repo.list_for_user(db, user_id)
    return {"children": [_child(row) for row in rows]}


def delete_child(child_id: UUID, user_id: UUID, transaction_factory, *, repo=repository):
    with transaction_factory() as db:
        profile = repo.lock_profile(db, child_id)
        if profile is None:
            raise ChildNotFound
        if not profile.is_owned_by(user_id):
            raise ChildNotOwned
        repo.soft_delete(db, profile)
    return {"deleted": True, "childId": str(child_id)}


def save_local_profile(conn, user_id: UUID, owner_id: UUID, child_id: UUID,
                       full_name, date_of_birth, gender, *, repo=repository):
    profile = ChildProfile(child_id, owner_id, full_name, date_of_birth, gender)
    if not profile.is_owned_by(user_id):
        raise ChildNotOwned("Profile must belong to authenticated user")
    with conn, conn.cursor() as cur:
        if not repo.upsert_local_profile(cur, profile):
            raise ChildNotOwned("Hồ sơ trẻ thuộc tài khoản khác")


def _child(row) -> dict:
    owner = bool(row["is_owner"])
    granted = row["permissions"] or {}
    access = {scope: "edit" if owner else granted.get(scope, "none") for scope in SCOPES}
    return {
        "id": str(row["id"]),
        "fullName": row["full_name"],
        "nickname": row["nickname"],
        "dateOfBirth": row["date_of_birth"],
        "gender": row["gender"],
        # owner: toàn quyền, sửa thông tin bé, chia sẻ; member: theo access
        "role": "owner" if owner else "member",
        "relationship": None if owner else row["member_relationship"],
        "access": access,
        "growthAccess": access["growth"],
        "teethingAccess": access["teething"],
    }
