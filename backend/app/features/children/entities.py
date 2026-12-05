"""Entities persisted by child profile management."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ChildProfile:
    table: ClassVar[str] = "child.children"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    owner_user_id: UUID
    full_name: str
    date_of_birth: date
    gender: str
    nickname: str | None = None
    avatar_url: str | None = None
    gestational_weeks: int | None = None
    birth_weight_kg: Decimal | None = None
    birth_height_cm: Decimal | None = None
    blood_type: str | None = None
    allergies: str | None = None
    note: str | None = None
    deleted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    ai_training_consent: bool = False
    ai_training_consent_at: datetime | None = None
    ai_training_consent_by: UUID | None = None

    def is_owned_by(self, user_id: UUID) -> bool:
        return self.owner_user_id == user_id


@dataclass(frozen=True, slots=True)
class OwnershipTransfer:
    table: ClassVar[str] = "child.ownership_transfers"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    child_id: UUID
    from_user_id: UUID
    to_user_id: UUID
    expires_at: datetime
    status: str = "pending"
    responded_at: datetime | None = None
    created_at: datetime | None = None
