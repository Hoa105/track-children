"""Entities for the mobile activity tracking tables."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ChildActivityProgress:
    table: ClassVar[str] = "activity.child_activity_progress"
    primary_key: ClassVar[tuple[str, ...]] = ("child_id", "activity_id")

    child_id: UUID
    activity_id: UUID
    updated_by: UUID | None = None
    status: str = "done"
    completed_at: datetime | None = None
    note: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ActivityFavorite:
    table: ClassVar[str] = "activity.activity_favorites"
    primary_key: ClassVar[tuple[str, ...]] = ("user_id", "activity_id")

    user_id: UUID
    activity_id: UUID
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ActivityGroup:
    table: ClassVar[str] = "activity.activity_groups"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    code: str
    name: str
    id: int | None = None
    description: str | None = None
    emoji: str | None = None
    tint_hex: str | None = None
    detail_kind: str = "move"
    sort_order: int = 0
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Activity:
    table: ClassVar[str] = "activity.activities"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    title: str
    age_from_months: int
    age_to_months: int
    id: UUID | None = None
    content: str = ""
    activity_type: str = "play"
    group_id: int | None = None
    status: str = "draft"
    summary: str | None = None
    duration_minutes: int | None = None
    materials: str | None = None
    thumbnail_url: str | None = None
    created_by: UUID | None = None
    published_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    goal: str | None = None
    material_items: list[str] | None = None
    safety_note: str | None = None
    needs_adult: bool = False
    lyrics: str | None = None
    movement_tip: str | None = None
    story_paragraphs: list[str] | None = None
    questions_to_ask: str | None = None
    ai_assessable: bool = False
    ai_rubric: dict | None = None
    kdst_item: str | None = None


@dataclass(frozen=True, slots=True)
class ActivityStep:
    table: ClassVar[str] = "activity.activity_steps"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    activity_id: UUID
    step_number: int
    instruction: str
    title: str | None = None
    image_url: str | None = None
    id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ActivityMedia:
    table: ClassVar[str] = "activity.activity_media"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    activity_id: UUID
    media_type: str
    url: str
    caption: str | None = None
    id: UUID | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    sort_order: int = 0
