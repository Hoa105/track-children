"""Quản trị kho hoạt động: nhóm, hoạt động, các bước, ảnh (quyền activity.write)."""

import uuid
from dataclasses import fields, replace
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from psycopg2 import errors
from psycopg2.extensions import connection as Connection

from app.features.activities.schema import (
    AdminActivityCreate,
    AdminActivityUpdate,
    AdminGroupCreate,
    AdminGroupUpdate,
    AdminMediaUpdate,
    AdminStepIn,
)
from app.shared.audit import audit
from . import admin_repository as repository
from .entities import Activity, ActivityGroup, ActivityMedia, ActivityStep

STATIC_DIR = Path(__file__).resolve().parents[3] / "static"
UPLOAD_PREFIX = "/static/activities/uploads"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# Nhận diện ảnh theo vài byte đầu, không tin Content-Type của trình duyệt
_IMAGE_SIGNATURES = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"))

_GROUP_COLUMNS = {"code", "name", "description", "emoji", "tint_hex", "detail_kind", "sort_order", "is_active"}


def _integrity(error: Exception) -> HTTPException:
    if isinstance(error, errors.UniqueViolation):
        return HTTPException(status.HTTP_409_CONFLICT, "Mã đã tồn tại")
    if isinstance(error, errors.ForeignKeyViolation):
        return HTTPException(status.HTTP_409_CONFLICT, "Nhóm không tồn tại")
    return HTTPException(422, "Dữ liệu không hợp lệ")


# ---------------------------------------------------------------------
# Nhóm
# ---------------------------------------------------------------------
def _group(repo, cur, group_id: int) -> dict:
    row = repo.get_group(cur, group_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy nhóm")
    return row


def list_groups(conn: Connection, *, repo=repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_groups(cur)


def create_group(conn: Connection, role: str, body: AdminGroupCreate, *, repo=repository) -> dict:
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k in _GROUP_COLUMNS}
    data["code"], data["name"] = body.code, body.name
    try:
        with conn, conn.cursor() as cur:
            group_id = repo.insert_group(cur, ActivityGroup(**data), data.keys())
            audit(cur, role, "create", "activity_group", group_id, None, data)
            return _group(repo, cur, group_id)
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


def update_group(conn: Connection, role: str, group_id: int, body: AdminGroupUpdate, *, repo=repository) -> dict:
    changes = body.model_dump(exclude_unset=True)
    try:
        with conn, conn.cursor() as cur:
            before = _group(repo, cur, group_id)
            if not changes:
                return before
            entry = ActivityGroup(**{field.name: before[field.name] for field in fields(ActivityGroup)
                                     if field.name in before})
            repo.update_group(cur, replace(entry, **changes), changes.keys())
            after = _group(repo, cur, group_id)
            audit(cur, role, "update", "activity_group", group_id, before, after)
            return after
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


# ---------------------------------------------------------------------
# Hoạt động
# ---------------------------------------------------------------------
def list_activities(conn: Connection, *, repo=repository) -> list[dict]:
    """Mọi trạng thái; lọc / tìm ở web (136+ dòng)."""
    with conn.cursor() as cur:
        return repo.list_activities(cur)


def _activity(repo, cur, activity_id: UUID) -> dict:
    activity = repo.get_activity(cur, activity_id)
    if activity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy hoạt động")
    return {**activity, "steps": repo.get_steps(cur, activity_id), "media": repo.get_activity_media(cur, activity_id)}


def _activity_entity(row: dict) -> Activity:
    return Activity(**{field.name: row[field.name] for field in fields(Activity) if field.name in row})


def get_activity(conn: Connection, activity_id: UUID, *, repo=repository) -> dict:
    with conn.cursor() as cur:
        return _activity(repo, cur, activity_id)


def create_activity(conn: Connection, role: str, body: AdminActivityCreate, *, repo=repository) -> dict:
    """Tạo bản nháp; soạn nội dung, bước, ảnh rồi mới xuất bản."""
    data = body.model_dump()
    try:
        with conn, conn.cursor() as cur:
            activity_id = repo.insert_activity(cur, Activity(**data, needs_adult=True))
            audit(cur, role, "create", "activity", activity_id, None, data)
            return _activity(repo, cur, activity_id)
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


def update_activity(conn: Connection, role: str, activity_id: UUID, body: AdminActivityUpdate, *, repo=repository) -> dict:
    changes = body.model_dump(exclude_unset=True)
    try:
        with conn, conn.cursor() as cur:
            before = _activity(repo, cur, activity_id)
            if not changes:
                return before
            ages = (
                changes.get("age_from_months", before["age_from_months"]),
                changes.get("age_to_months", before["age_to_months"]),
            )
            if ages[0] > ages[1]:
                raise HTTPException(422, "Tuổi bắt đầu phải nhỏ hơn hoặc bằng tuổi kết thúc")
            publishing = changes.get("status") == "published" and before["status"] != "published"
            content = changes.get("content", before["content"]) or ""
            if publishing and not content.strip() and not before["steps"]:
                raise HTTPException(422, "Cần có nội dung hoặc ít nhất 1 bước trước khi xuất bản")
            repo.update_activity(
                cur, replace(_activity_entity(before), **changes), changes.keys(),
                first_publish=publishing and before["published_at"] is None,
            )
            after = _activity(repo, cur, activity_id)
            audit(cur, role, "publish" if publishing else "update", "activity", activity_id,
                  _brief(before), _brief(after))
            return after
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


def _brief(activity: dict) -> dict:
    """Bản ghi nhật ký: bỏ danh sách bước / ảnh cho gọn."""
    return {k: v for k, v in activity.items() if k not in ("steps", "media")}


def replace_steps(conn: Connection, role: str, activity_id: UUID, steps: list[AdminStepIn], *, repo=repository) -> dict:
    """Ghi đè các bước theo thứ tự gửi lên (đánh số 1..n).

    Sửa tại chỗ theo số thứ tự thay vì xóa hết rồi thêm lại: diary_entry_steps tham
    chiếu step id (ON DELETE CASCADE), xóa sẽ mất các bước phụ huynh đã đánh dấu.
    Chỉ các bước thừa ở cuối bị xóa.
    """
    with conn, conn.cursor() as cur:
        before = _activity(repo, cur, activity_id)
        urls = {m["url"] for m in before["media"]}
        if any(s.image_url and s.image_url not in urls for s in steps):
            raise HTTPException(422, "Ảnh của bước phải là ảnh đã tải lên cho hoạt động này")
        for number, step in enumerate(steps, 1):
            entry = ActivityStep(activity_id, number, step.instruction.strip(), step.title, step.image_url)
            if number <= len(before["steps"]):
                repo.update_step(cur, entry)
            else:
                repo.insert_step(cur, entry)
        activity = _activity_entity(before)
        repo.remove_trailing_steps(cur, activity, len(steps))
        repo.touch_activity(cur, activity)
        after = _activity(repo, cur, activity_id)
        audit(cur, role, "update_steps", "activity", activity_id,
              {"steps": before["steps"]}, {"steps": after["steps"]})
        return after


# ---------------------------------------------------------------------
# Ảnh
# ---------------------------------------------------------------------
async def upload_image(
    conn: Connection, role: str, activity_id: UUID, file: UploadFile, caption: str | None, *, repo=repository,
) -> dict:
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Ảnh tối đa 5 MB")
    ext = next((e for sig, e in _IMAGE_SIGNATURES if data.startswith(sig)), None)
    if ext is None and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    if ext is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Chỉ nhận ảnh JPG, PNG hoặc WebP")

    with conn, conn.cursor() as cur:
        activity = _activity_entity(_activity(repo, cur, activity_id))
        name = f"{uuid.uuid4().hex}{ext}"
        folder = STATIC_DIR / "activities" / "uploads" / str(activity_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        url = f"{UPLOAD_PREFIX}/{activity_id}/{name}"
        media_id = repo.insert_media(cur, ActivityMedia(activity_id, "image", url, caption))
        # Hoạt động chưa có ảnh đại diện: dùng ảnh đầu tiên
        repo.set_default_thumbnail(cur, replace(activity, thumbnail_url=url))
        audit(cur, role, "upload", "activity_media", media_id, None, {"activityId": activity_id, "url": url})
        return _activity(repo, cur, activity_id)


def _media(repo, cur, media_id: UUID) -> dict:
    media = repo.get_media(cur, media_id)
    if media is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy ảnh")
    return media


def update_media(conn: Connection, role: str, media_id: UUID, body: AdminMediaUpdate, *, repo=repository) -> dict:
    changes = body.model_dump(exclude_unset=True)
    with conn, conn.cursor() as cur:
        before = _media(repo, cur, media_id)
        if changes:
            repo.update_media(cur, replace(ActivityMedia(**before), **changes), changes.keys())
            audit(cur, role, "update", "activity_media", media_id, before, changes)
        return _activity(repo, cur, before["activity_id"])


def delete_media(conn: Connection, role: str, media_id: UUID, *, repo=repository) -> dict:
    """Xóa ảnh; gỡ khỏi ảnh đại diện / các bước. File chỉ bị xóa nếu do admin tải lên."""
    with conn, conn.cursor() as cur:
        media = _media(repo, cur, media_id)
        activity_id, url = media["activity_id"], media["url"]
        repo.delete_media(cur, ActivityMedia(**media))
        audit(cur, role, "delete", "activity_media", media_id, dict(media), None)
        result = _activity(repo, cur, activity_id)
    if url.startswith(UPLOAD_PREFIX + "/"):
        (STATIC_DIR / url.removeprefix("/static/")).unlink(missing_ok=True)
    return result
