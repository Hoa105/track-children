"""PostgreSQL entity and write target for a child's tooth."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ChildTooth:
    table: ClassVar[str] = "health.child_teeth"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    tooth_code: str
    erupted_at: date
    note: str | None = None
    created_by: UUID | None = None
    updated_by: UUID | None = None
    version: UUID | None = None
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ChildToothVersion:
    table: ClassVar[str] = ChildTooth.table

    child_id: UUID
    tooth_code: str
    version: UUID | None
