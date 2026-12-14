"""Diary synchronization and media upload coordination."""

import mimetypes
from enum import Enum, auto
from pathlib import Path
from uuid import UUID

from fastapi import UploadFile
from psycopg2.extensions import connection as Connection

from app.features.diary.schema import DiaryEntryIn
from app.shared import storage

from . import repository
from .entities import (
    DiaryEntry,
    DiaryEntryDeletion,
    DiaryEntryDomain,
    DiaryEntryDomainReplacement,
    DiaryMedia,
    DiaryMediaSelection,
)

SCOPE = "diary"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".gif"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".3gp", ".webm", ".mkv"}


class DiaryErrorKind(Enum):
    NOT_FOUND = auto()
    GONE = auto()
    UNSUPPORTED_MEDIA = auto()
    TOO_LARGE = auto()
    CONFLICT = auto()
    UNAVAILABLE = auto()


class DiaryError(Exception):
    def __init__(self, kind: DiaryErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


def _media_item(media_storage, row: dict, base_url: str) -> dict:
    url, expires_at = media_storage.presign(row["storage_key"], base_url)
    return {
        "id": row["id"],
        "type": row["media_type"],
        "url": url,
        "expires_at": expires_at,
        "size_bytes": row["size_bytes"],
    }


def _with_media(repo, media_storage, cur, entries: list[dict], base_url: str) -> list[dict]:
    by_entry: dict = {entry["pk"]: [] for entry in entries}
    if by_entry:
        for row in repo.media_for_entries(cur, by_entry):
            by_entry[row["entry_id"]].append(_media_item(media_storage, row, base_url))
    return [{**entry, "media": by_entry[entry["pk"]]} for entry in entries]


def _entry_pk(repo, cur, child_id: UUID, entry_id: str) -> UUID:
    pk = repo.entry_id_for_ref(cur, child_id, entry_id)
    if pk is None:
        raise DiaryError(DiaryErrorKind.NOT_FOUND, "Không tìm thấy nhật ký")
    return pk


def list_entries(conn: Connection, child_id: UUID, base_url: str, *,
                 repo=repository, media_storage=storage) -> list[dict]:
    with conn.cursor() as cur:
        return _with_media(repo, media_storage, cur, repo.list_entries(cur, child_id), base_url)


def save_entry(
    conn: Connection,
    child_id: UUID,
    user_id: UUID,
    entry_id: str,
    body: DiaryEntryIn,
    base_url: str,
    *,
    repo=repository,
    media_storage=storage,
) -> dict:
    entry = DiaryEntry(
        child_id=child_id,
        author_id=user_id,
        client_ref=entry_id,
        content=body.note,
        mood=body.mood,
        entry_at=body.date.replace(tzinfo=None),
        activity_ref=body.activity_id,
        activity_name=body.activity_name,
        video_insight=body.insight,
        media_order=tuple(item.id for item in body.media),
    )
    with conn, conn.cursor() as cur:
        if not repo.lock_active_child(cur, child_id):
            raise DiaryError(DiaryErrorKind.NOT_FOUND, "Không tìm thấy hồ sơ trẻ")
        pk = repo.upsert_entry(cur, entry)
        if pk is None:
            raise DiaryError(DiaryErrorKind.GONE, "Nhật ký này đã bị xóa")
        domains = tuple(DiaryEntryDomain(pk, domain_id) for domain_id in repo.domain_ids(cur, body.domains))
        repo.replace_domains(cur, DiaryEntryDomainReplacement(pk, domains))
        removed = repo.prune_media(cur, DiaryMediaSelection(pk, entry.media_order))
        saved = _with_media(repo, media_storage, cur, [repo.get_entry(cur, pk)], base_url)[0]
    for key in removed:
        media_storage.remove(key)
    return saved


def _media_kind(upload: UploadFile) -> tuple[str, str]:
    suffix = Path(upload.filename or "").suffix.lower()
    content_type = (upload.content_type or "").lower()
    if content_type.startswith("image/") or suffix in IMAGE_SUFFIXES:
        return "image", suffix if suffix in IMAGE_SUFFIXES else ".jpg"
    if content_type.startswith("video/") or suffix in VIDEO_SUFFIXES:
        return "video", suffix if suffix in VIDEO_SUFFIXES else ".mp4"
    raise DiaryError(DiaryErrorKind.UNSUPPORTED_MEDIA, "Chỉ nhận ảnh hoặc video")


def upload_media(
    conn: Connection,
    child_id: UUID,
    entry_id: str,
    media_id: UUID,
    upload: UploadFile,
    base_url: str,
    *,
    image_max_mb: int,
    video_max_mb: int,
    repo=repository,
    media_storage=storage,
) -> dict:
    kind, suffix = _media_kind(upload)
    limit_mb = image_max_mb if kind == "image" else video_max_mb
    size = upload.size
    if size is None:
        upload.file.seek(0, 2)
        size = upload.file.tell()
        upload.file.seek(0)
    if size > limit_mb * 1024 * 1024:
        raise DiaryError(DiaryErrorKind.TOO_LARGE, f"{'Ảnh' if kind == 'image' else 'Video'} vượt quá {limit_mb} MB")

    key = f"diary/{child_id}/{media_id}{suffix}"
    content_type = (upload.content_type or "").lower()
    if not content_type.startswith(f"{kind}/"):
        content_type = mimetypes.guess_type(f"x{suffix}")[0] or (
            "image/jpeg" if kind == "image" else "video/mp4"
        )
    with conn, conn.cursor() as cur:
        if not repo.lock_active_child(cur, child_id):
            raise DiaryError(DiaryErrorKind.NOT_FOUND, "Không tìm thấy hồ sơ trẻ")
        pk = _entry_pk(repo, cur, child_id, entry_id)
        media = DiaryMedia(media_id, pk, kind, storage_key=key, status="uploading", content_type=content_type)
        if not repo.begin_upload(cur, media):
            raise DiaryError(DiaryErrorKind.CONFLICT, "File thuộc nhật ký khác")
        # Keep the child lock through the storage write so deletion cannot queue
        # cleanup before an authorized upload has finished.
        try:
            media_storage.put(key, upload.file, size, content_type)
        except media_storage.StorageError:
            repo.mark_upload_failed(cur, media.failed())
            row = None
        else:
            row = repo.mark_upload_ready(cur, media.uploaded(size))
    if row is None:
        raise DiaryError(DiaryErrorKind.UNAVAILABLE, "Chưa lưu được file, vui lòng thử lại") from None
    return _media_item(media_storage, row, base_url)


def media_url(
    conn: Connection, child_id: UUID, entry_id: str, media_id: UUID, base_url: str, *,
    repo=repository, media_storage=storage,
) -> dict:
    with conn.cursor() as cur:
        pk = _entry_pk(repo, cur, child_id, entry_id)
        key = repo.ready_media_key(cur, pk, media_id)
    if key is None:
        raise DiaryError(DiaryErrorKind.NOT_FOUND, "Không tìm thấy file")
    url, expires_at = media_storage.presign(key, base_url)
    return {"url": url, "expires_at": expires_at}


def delete_entry(
    conn: Connection, child_id: UUID, user_id: UUID, entry_id: str, *,
    repo=repository, media_storage=storage,
) -> None:
    with conn, conn.cursor() as cur:
        pk = repo.soft_delete_entry(cur, DiaryEntryDeletion(child_id, entry_id, user_id))
        keys = repo.mark_media_deleted(cur, DiaryMediaSelection(pk)) if pk is not None else []
    for key in keys:
        media_storage.remove(key)
