"""PostgreSQL entities and write targets for notifications and device registration."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Notification:
    table: ClassVar[str] = "notification.notifications"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    user_id: UUID
    title: str
    body: str
    id: UUID | None = None
    type_id: int | None = None
    reminder_id: UUID | None = None
    target_type: str | None = None
    target_id: str | None = None
    data: dict | None = None
    read_at: datetime | None = None
    created_at: datetime | None = None
    child_id: UUID | None = None
    scope: str | None = None
    event_key: str | None = None
    resolved_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class NotificationPreferences:
    table: ClassVar[str] = "notification.preferences"
    primary_key: ClassVar[tuple[str, ...]] = ("user_id",)

    user_id: UUID
    push_enabled: bool = True
    timezone_offset: int = 420
    send_hour: int = 8
    send_minute: int = 0
    growth_interval_days: int = 30


@dataclass(frozen=True, slots=True)
class DeviceToken:
    table: ClassVar[str] = "account.device_tokens"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    user_id: UUID
    fcm_token: str
    platform: str
    session_id: UUID | None = None
    id: UUID | None = None
    is_active: bool = True
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Reminder:
    table: ClassVar[str] = "notification.reminders"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    user_id: UUID
    type_id: int
    remind_at: datetime
    id: UUID | None = None
    child_id: UUID | None = None
    ref_type: str | None = None
    ref_id: str | None = None
    status: str = "scheduled"
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class NotificationReadSelection:
    table: ClassVar[str] = Notification.table

    user_id: UUID
    ids: tuple[UUID, ...]
    all: bool


@dataclass(frozen=True, slots=True)
class ScopedNotifications:
    table: ClassVar[str] = Notification.table

    user_id: UUID
    child_id: UUID
    scope: str


@dataclass(frozen=True, slots=True)
class NotificationEvent:
    table: ClassVar[str] = Notification.table

    key: str


@dataclass(frozen=True, slots=True)
class DeviceTokenForUser:
    table: ClassVar[str] = DeviceToken.table

    user_id: UUID
    fcm_token: str


@dataclass(frozen=True, slots=True)
class PushOutboxEntry:
    table: ClassVar[str] = "notification.push_outbox"
    primary_key: ClassVar[tuple[str, ...]] = ("notification_id", "device_token_id")

    notification_id: UUID
    device_token_id: UUID
    attempts: int = 0
    status: str = "queued"
    next_attempt_at: datetime | None = None
    last_error: str | None = None


@dataclass(frozen=True, slots=True)
class PendingPushNotifications:
    table: ClassVar[str] = PushOutboxEntry.table

    max_age: timedelta = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class UnregisteredDevice:
    table: ClassVar[str] = DeviceToken.table

    id: UUID


@dataclass(frozen=True, slots=True)
class DeviceTokensForUser:
    table: ClassVar[str] = DeviceToken.table

    user_id: UUID


@dataclass(frozen=True, slots=True)
class DeviceTokensForSession:
    table: ClassVar[str] = DeviceToken.table

    session_id: UUID
