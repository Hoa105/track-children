"""Entities persisted by the mobile milestone assessment workflow."""

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Assessment:
    table: ClassVar[str] = "assessment.assessments"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    child_id: UUID
    caregiver_id: UUID | None
    question_set_id: UUID
    birth_date_used: date | None
    age_basis: str = "chronological"
    due_date_used: date | None = None
    regression_response: str | None = None
    caregiver_concern: str | None = None
    caregiver_note: str | None = None
    status: str = "in_progress"
    update_version: int = 1
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None

    def with_responses(self, regression: str | None, concern: str | None) -> "Assessment":
        return replace(self, regression_response=regression, caregiver_concern=concern,
                       update_version=self.update_version + 1)

    def complete(self) -> "Assessment":
        return replace(self, status="completed", update_version=self.update_version + 1)


@dataclass(frozen=True, slots=True)
class AssessmentQuestion:
    table: ClassVar[str] = "assessment.assessment_questions"
    primary_key: ClassVar[tuple[str, ...]] = ("assessment_id", "content_item_id")

    assessment_id: UUID
    content_item_id: UUID
    revision: int
    order_index: int


@dataclass(frozen=True, slots=True)
class AssessmentAnswer:
    table: ClassVar[str] = "assessment.assessment_answers"
    primary_key: ClassVar[tuple[str, ...]] = ("assessment_id", "content_item_id")

    assessment_id: UUID
    content_item_id: UUID
    answer: str
    note: str | None = None
    answered_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AssessmentResult:
    table: ClassVar[str] = "assessment.assessment_results"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    assessment_id: UUID
    rules_version: str
    question_set_version: str
    skill_content_versions: dict[str, int]
    engine_snapshot: dict
    view_snapshot: dict
    snapshot_schema_version: str
    idempotency_key: str | None = None
    id: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class QuestionSet:
    table: ClassVar[str] = "assessment.question_sets"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    code: str
    age_months: int
    version: str
    locale: str
    source_name: str
    created_by: UUID | None = None
    id: UUID | None = None
    is_active: bool = False
    deleted_at: datetime | None = None
    status: str = "draft"
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ContentItem:
    table: ClassVar[str] = "assessment.content_items"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    kind: str
    stable_code: str
    question_set_id: UUID | None
    source_domain: str | None
    app_domain: str | None
    order_index: int | None
    created_by: UUID | None = None
    updated_by: UUID | None = None
    id: UUID | None = None
    current_revision: int = 1
    published_revision: int | None = None
    is_active: bool = False
    deleted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ContentRevision:
    table: ClassVar[str] = "assessment.content_revisions"
    primary_key: ClassVar[tuple[str, ...]] = ("content_item_id", "revision")

    content_item_id: UUID
    revision: int
    locale: str
    payload: dict
    source_refs: list[dict]
    created_by: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ContentReview:
    table: ClassVar[str] = "assessment.content_reviews"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    content_item_id: UUID
    revision: int
    review_type: str
    decision: str
    reviewer_id: UUID
    evidence_ref: str | None = None
    note: str | None = None
    id: int | None = None
    reviewed_at: datetime | None = None
