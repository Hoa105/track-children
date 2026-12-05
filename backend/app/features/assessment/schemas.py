"""API request and response DTOs for mobile milestone assessment."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class StartBody(BaseModel):
    id: UUID
    chronological_guidance_confirmed: bool = False


class SaveBody(BaseModel):
    expected_version: int = Field(ge=1)
    answers: dict[str, Literal["achieved", "not_yet", "not_observed"]]
    regression: Literal["yes", "no", "unsure"] | None = None
    caregiver_concern: Literal["yes", "no"] | None = None


class CompleteBody(BaseModel):
    expected_version: int = Field(ge=1)


@dataclass(frozen=True, slots=True)
class AssessmentAttempt:
    """Read-model DTO returned by assessment start/load/save/complete and overview draft."""

    id: UUID
    age_months: int
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    version: int
    answers: dict
    regression: str | None
    caregiver_concern: str | None
    editable: bool
    questions: list
    result: dict | None
