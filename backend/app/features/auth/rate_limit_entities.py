"""Models for counters persisted by the SQLite rate limiter."""

from dataclasses import dataclass, field
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class RateLimitCounter:
    table: ClassVar[str] = "counters"
    primary_key: ClassVar[tuple[str, ...]] = ("key",)

    key: str = field(repr=False)
    attempts: int = 1
    resets_at: float | None = None


@dataclass(frozen=True, slots=True)
class ExpiredRateLimitCounters:
    table: ClassVar[str] = RateLimitCounter.table

    resets_at: float
