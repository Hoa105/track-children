"""Entities persisted by the mobile vaccination record and plan workflows."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ChildVaccination:
    table: ClassVar[str] = "health.child_vaccinations"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    status: str
    created_by: UUID
    updated_by: UUID
    id: UUID | None = None
    schedule_id: int | None = None
    vaccinated_at: date | None = None
    place: str | None = None
    lot_number: str | None = None
    reaction_note: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    vaccine_id: int | None = None
    custom_name: str | None = None
    custom_disease: str | None = None
    dose_label: str | None = None
    scheduled_date: date | None = None
    appointment_place: str | None = None
    note: str | None = None
    client_ref: str | None = None
    group_ref: str | None = None
    product_id: int | None = None
    occurrence: int = 0

    @property
    def keep_appointment(self) -> bool:
        return self.status == "done"


@dataclass(frozen=True, slots=True)
class ChildVaccinePlan:
    table: ClassVar[str] = "health.child_vaccine_plans"
    primary_key: ClassVar[tuple[str, ...]] = ("child_id", "vaccine_id")

    child_id: UUID
    vaccine_id: int
    included: bool
    updated_by: UUID | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class VaccinationForChild:
    table: ClassVar[str] = ChildVaccination.table

    child_id: UUID
    client_ref: str
    schedule_code: str
    occurrence: int


@dataclass(frozen=True, slots=True)
class VaccinePlanForChild:
    table: ClassVar[str] = ChildVaccinePlan.table

    child_id: UUID
    vaccine_id: int


@dataclass(frozen=True, slots=True)
class Vaccine:
    table: ClassVar[str] = "health.vaccines"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    code: str
    name: str
    id: int | None = None
    disease: str | None = None
    is_mandatory: bool = False
    description: str | None = None
    is_active: bool = True
    choice_group: str | None = None
    choice_option: str | None = None
    choice_label: str | None = None
    choice_default: bool = False
    sort_order: int = 100


@dataclass(frozen=True, slots=True)
class VaccineProduct:
    table: ClassVar[str] = "health.vaccine_products"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    vaccine_id: int
    code: str
    name: str
    id: int | None = None
    origin: str | None = None
    dose_count: int | None = None
    note: str | None = None
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class VaccineSchedule:
    table: ClassVar[str] = "health.vaccine_schedules"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    vaccine_id: int
    dose_number: int
    age_months: int
    age_from_days: int | None = None
    id: int | None = None
    code: str | None = None
    dose_label: str | None = None
    age_weeks: int | None = None
    offset_days: int = 0
    age_to_days: int | None = None
    after_schedule_id: int | None = None
    min_interval_days: int | None = None
    repeat_every_months: int | None = None
    repeat_until_months: int | None = None
    is_mandatory: bool | None = None
    note: str | None = None
    is_active: bool = True
