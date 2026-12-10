"""Child profile access rules and transaction boundaries."""

from dataclasses import asdict
from uuid import UUID, uuid4

from app.features.growth import repository as growth_repository
from app.features.growth.entities import GrowthEvaluationsForChild
from app.shared import storage
from app.shared.avatar_refs import avatar_url, managed_key
from . import repository
from .entities import ChildProfile
from .schemas import ChildProfileWrite

SCOPES = ("growth", "assessment", "vaccination", "teething", "diary", "activities")


class ChildNotFound(Exception):
    """The requested active profile does not exist."""


class ChildNotOwned(Exception):
    """Only the owner can change or delete a profile."""


class ChildIdUnavailable(Exception):
    """The supplied creation ID belongs to a different or deleted profile."""


def list_children(user_id: UUID, transaction_factory, *, repo=repository):
    with transaction_factory() as db:
        rows = repo.list_for_user(db, user_id)
    return {"children": [_child(row) for row in rows]}


def _profile(child_id: UUID, user_id: UUID, body: ChildProfileWrite) -> ChildProfile:
    return ChildProfile(
        child_id, user_id, body.fullName, body.dateOfBirth, body.gender,
        gestational_weeks=body.gestationalWeeks, birth_weight_kg=body.birthWeightKg,
    )


def _owner_response(row) -> dict:
    return _child({**row, "is_owner": True, "permissions": {}})


def create_child(user_id, body, transaction_factory, *, repo=repository):
    profile = _profile(body.id or uuid4(), user_id, body)
    with transaction_factory() as db:
        row = repo.insert_profile(db, profile)
        if row is None:
            existing = repo.lock_profile(db, profile.id)
            if existing is None or not existing.is_owned_by(user_id):
                raise ChildIdUnavailable
            return _owner_response(asdict(existing)), False
        return _owner_response(row), True


def update_child(child_id, user_id, body, transaction_factory, *, repo=repository):
    with transaction_factory() as db:
        existing = repo.lock_profile(db, child_id)
        if existing is None:
            raise ChildNotFound
        if not existing.is_owned_by(user_id):
            raise ChildNotOwned
        profile = _profile(child_id, user_id, body)
        row = repo.update_profile(db, profile)
        if (existing.date_of_birth, existing.gender, existing.gestational_weeks) != (
            profile.date_of_birth, profile.gender, profile.gestational_weeks,
        ):
            growth_repository.invalidate_for_child(db, GrowthEvaluationsForChild(child_id))
        return _owner_response(row)


def delete_child(child_id: UUID, user_id: UUID, transaction_factory, *, repo=repository):
    with transaction_factory() as db:
        profile = repo.lock_profile(db, child_id)
        if profile is None:
            raise ChildNotFound
        if not profile.is_owned_by(user_id):
            raise ChildNotOwned
        repo.soft_delete(db, profile)
    if key := managed_key(profile.avatar_url, "child", child_id):
        storage.remove(key)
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
        "avatarUrl": avatar_url(row.get("avatar_url"), "child", row["id"]),
        # owner: toàn quyền, sửa thông tin bé, chia sẻ; member: theo access
        "role": "owner" if owner else "member",
        "relationship": None if owner else row["member_relationship"],
        "access": access,
        "growthAccess": access["growth"],
        "teethingAccess": access["teething"],
        **({
            "gestationalWeeks": row.get("gestational_weeks"),
            "birthWeightKg": row.get("birth_weight_kg"),
        } if owner else {}),
    }
