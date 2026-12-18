"""Table model and transition data for persisted video insight jobs."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import ClassVar, Literal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DiaryVideoInsight:
    table: ClassVar[str] = "ai_vision.diary_video_insights"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    requested_by: UUID
    activity_ref: str
    activity_group: str
    context: dict
    consented_at: datetime
    video_path: str | None = None
    id: UUID | None = None
    video_seconds: Decimal | None = None
    status: str = "pending"
    attempts: int = 0
    run_after: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    evidence: dict | None = None
    result: dict | None = None
    llm_model: str | None = None
    prompt_version: str | None = None
    usage: dict | None = None
    error: str | None = None
    message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    kdst_assessment: dict | None = None


@dataclass(frozen=True, slots=True)
class InsightCompletion:
    table: ClassVar[str] = DiaryVideoInsight.table

    id: UUID
    result: dict
    video_seconds: float
    llm_model: str
    prompt_version: str
    usage: dict
    evidence: dict | None = None
    kdst_assessment: dict | None = None


@dataclass(frozen=True, slots=True)
class InsightRejection:
    table: ClassVar[str] = DiaryVideoInsight.table

    id: UUID
    message: str
    video_seconds: float | None


@dataclass(frozen=True, slots=True)
class InsightRetry:
    table: ClassVar[str] = DiaryVideoInsight.table

    id: UUID
    error: str
    run_after: datetime


@dataclass(frozen=True, slots=True)
class RetryFailedInsight:
    id: UUID
    child_id: UUID
    requested_by: UUID
    finished_at: datetime
    video_path: str


@dataclass(frozen=True, slots=True)
class InsightFailure:
    table: ClassVar[str] = DiaryVideoInsight.table

    id: UUID
    error: str
    message: str


@dataclass(frozen=True, slots=True)
class InsightVideoRemoval:
    table: ClassVar[str] = DiaryVideoInsight.table

    id: UUID


@dataclass(frozen=True, slots=True)
class InsightsForChild:
    table: ClassVar[str] = DiaryVideoInsight.table

    child_id: UUID


@dataclass(frozen=True, slots=True)
class StaleInsights:
    table: ClassVar[str] = DiaryVideoInsight.table

    older_than: timedelta


@dataclass(frozen=True, slots=True)
class InsightClaim:
    table: ClassVar[str] = DiaryVideoInsight.table

    status: Literal["running"] = "running"
