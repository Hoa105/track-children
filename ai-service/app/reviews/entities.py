"""Persisted progress review and its child-scoped deletion target."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ProgressReview:
    table: ClassVar[str] = "ai_vision.progress_reviews"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    requested_by: UUID
    activity_ref: str | None
    activity_group: str | None
    activity_title: str
    insight_ids: tuple[UUID, ...]
    period_from: datetime
    period_to: datetime
    result: dict
    metrics: list[dict]
    llm_model: str | None
    prompt_version: str
    usage: dict | None
    id: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ReviewsForChild:
    table: ClassVar[str] = ProgressReview.table

    child_id: UUID
