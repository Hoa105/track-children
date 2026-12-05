"""Entities and table-scoped write targets for growth tracking."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class GrowthMeasurement:
    table: ClassVar[str] = "growth.measurements"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    metric: str
    value: Decimal
    measured_on: date
    measured_at: datetime
    measure_position: str | None
    created_by: UUID | None
    note: str | None = None
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class GrowthEvaluation:
    table: ClassVar[str] = "growth.evaluations"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    measurement_id: UUID
    indicator: str
    z_score: Decimal
    classification: str
    paired_measurement_id: UUID | None = None
    standard_version: str = "WHO-2006"
    id: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class GrowthReminderSetting:
    table: ClassVar[str] = "growth.reminder_settings"
    primary_key: ClassVar[tuple[str, ...]] = ("child_id", "user_id", "metric")

    child_id: UUID
    user_id: UUID
    metric: str
    enabled: bool = True
    snoozed_until: date | None = None
    appointment_on: date | None = None
    updated_at: datetime | None = None
    mode: str = "age_based"
    interval_days: int | None = None


@dataclass(frozen=True, slots=True)
class GrowthMeasurementRemoval:
    table: ClassVar[str] = GrowthMeasurement.table

    child_id: UUID
    measurement_id: UUID


@dataclass(frozen=True, slots=True)
class GrowthEvaluationsForChild:
    table: ClassVar[str] = GrowthEvaluation.table

    child_id: UUID


@dataclass(frozen=True, slots=True)
class GrowthEvaluationsForMeasurements:
    table: ClassVar[str] = GrowthEvaluation.table

    measurement_ids: tuple[UUID, ...]


@dataclass(frozen=True, slots=True)
class GrowthRemindersForMetric:
    table: ClassVar[str] = GrowthReminderSetting.table

    child_id: UUID
    metric: str
