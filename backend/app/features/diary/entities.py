"""PostgreSQL entities and write targets for diary synchronization."""

from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DiaryEntry:
    table: ClassVar[str] = "diary.diary_entries"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    author_id: UUID
    id: UUID | None = None
    title: str | None = None
    content: str | None = None
    entry_date: date | None = None
    mood: str | None = None
    tags: tuple[str, ...] | None = None
    updated_by: UUID | None = None
    deleted_by: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    activity_id: UUID | None = None
    self_rating: str | None = None
    client_ref: str | None = None
    entry_at: datetime | None = None
    activity_ref: str | None = None
    activity_name: str | None = None
    video_insight: dict | None = None
    media_order: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class DiaryEntryDomain:
    table: ClassVar[str] = "diary.diary_entry_domains"
    primary_key: ClassVar[tuple[str, ...]] = ("entry_id", "domain_id")

    entry_id: UUID
    domain_id: int


@dataclass(frozen=True, slots=True)
class DiaryMedia:
    table: ClassVar[str] = "diary.diary_media"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    entry_id: UUID
    media_type: str
    url: str | None = None
    sort_order: int = 0
    storage_key: str | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    size_bytes: int | None = None
    status: str = "ready"
    created_at: datetime | None = None
    content_type: str | None = None

    def uploaded(self, size_bytes: int) -> "DiaryMedia":
        return replace(self, status="ready", size_bytes=size_bytes)

    def failed(self) -> "DiaryMedia":
        return replace(self, status="failed")


@dataclass(frozen=True, slots=True)
class DiaryEntryDeletion:
    entry_table: ClassVar[str] = DiaryEntry.table

    child_id: UUID
    client_ref: str
    deleted_by: UUID


@dataclass(frozen=True, slots=True)
class DiaryMediaSelection:
    media_table: ClassVar[str] = DiaryMedia.table

    entry_id: UUID
    keep: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class DiaryEntryDomainReplacement:
    domain_table: ClassVar[str] = DiaryEntryDomain.table

    entry_id: UUID
    links: tuple[DiaryEntryDomain, ...]
