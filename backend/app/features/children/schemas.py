from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChildProfileWrite(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    fullName: str = Field(min_length=1, max_length=150)
    dateOfBirth: date
    gender: Literal["male", "female"]
    gestationalWeeks: int | None = Field(default=None, ge=22, le=45)
    birthWeightKg: Decimal | None = Field(default=None, gt=0, max_digits=4, decimal_places=2)

    @field_validator("dateOfBirth")
    @classmethod
    def validate_birth_date(cls, value: date) -> date:
        if value > datetime.now(timezone(timedelta(hours=7))).date():
            raise ValueError("Birth date cannot be in the future")
        return value


class ChildProfileCreate(ChildProfileWrite):
    # The app can reuse an existing local UUID on retry or when importing.
    id: UUID | None = None
