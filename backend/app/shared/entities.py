"""Entities for tables shared by multiple backend features."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DevelopmentalDomain:
    table: ClassVar[str] = "criteria.developmental_domains"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: int
    code: str
    name: str
    sort_order: int
    assessment_code: str


@dataclass(frozen=True, slots=True)
class ChildDataChangeLog:
    table: ClassVar[str] = "child.child_data_change_logs"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    user_id: UUID | None
    data_scope: str
    entity_type: str
    entity_id: UUID | None
    action: Literal["create", "update", "delete"]
    changes: dict[str, object] | None
    id: int | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AdminAuditLog:
    table: ClassVar[str] = "admin.admin_audit_logs"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    action: str
    entity_type: str
    entity_id: str | None
    admin_user_id: UUID | None = None
    before_data: dict | None = None
    after_data: dict | None = None
    id: int | None = None
    created_at: datetime | None = None
