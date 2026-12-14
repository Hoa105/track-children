import logging
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from PIL import Image, ImageOps
from psycopg import Error as DatabaseError, sql

from app.core.database import transaction
from app.features.auth.dependencies import current_user_id
from app.shared import storage
from app.shared.avatar_refs import avatar_url, managed_key

router = APIRouter(prefix="/api/v1", tags=["Mobile Avatars"])
log = logging.getLogger(__name__)

_MAX_BYTES = 5 * 1024 * 1024
_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
_TABLES = {
    "account": sql.Identifier("account", "users"),
    "child": sql.Identifier("child", "children"),
}
Kind = Literal["account", "child"]


def _image(file: UploadFile) -> bytes:
    raw = file.file.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise HTTPException(413, "AVATAR_TOO_LARGE")
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as source:
            if max(source.size) > 4096 or source.width * source.height > 12_000_000:
                raise HTTPException(413, "AVATAR_TOO_LARGE")
            picture = ImageOps.exif_transpose(source).convert("RGB")
            picture.thumbnail((512, 512))
            output = BytesIO()
            picture.save(output, "JPEG", quality=88)
            return output.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise HTTPException(415, "INVALID_AVATAR_IMAGE") from error


def _profile(db, kind: Kind, profile_id: UUID, actor: UUID):
    """Lock the active profile before changing its avatar reference."""
    if kind == "account":
        row = db.execute(
            "SELECT avatar_url FROM account.users WHERE id=%s AND status='active' FOR UPDATE",
            (actor,),
        ).fetchone()
    else:
        row = db.execute(
            """SELECT c.avatar_url, c.owner_user_id FROM child.children c
               WHERE c.id=%s AND c.deleted_at IS NULL AND (
                   c.owner_user_id=%s OR EXISTS (
                       SELECT 1 FROM child.child_members m
                       WHERE m.child_id=c.id AND m.user_id=%s AND m.status='active'
                   )
               ) FOR UPDATE OF c""",
            (profile_id, actor, actor),
        ).fetchone()
    if not row:
        raise HTTPException(404, "PROFILE_NOT_FOUND")
    if kind == "child" and row["owner_user_id"] != actor:
        raise HTTPException(403, "CHILD_NOT_OWNED")
    return row


def _replace(kind: Kind, profile_id: UUID, actor: UUID, file: UploadFile | None):
    new_key = None
    if file is not None:
        with transaction() as db:
            _profile(db, kind, profile_id, actor)
        image = _image(file)
        new_key = f"avatars/{kind}/{profile_id}/{uuid4().hex}.jpg"
    updated = False
    try:
        with transaction() as db:
            profile = _profile(db, kind, profile_id, actor)
            if new_key is not None:
                storage.put(new_key, BytesIO(image), len(image), "image/jpeg")
            previous = managed_key(profile["avatar_url"], kind, profile_id)
            db.execute(
                sql.SQL("UPDATE {} SET avatar_url=%s WHERE id=%s").format(_TABLES[kind]),
                (new_key, profile_id),
            )
            updated = True
    except storage.StorageError as error:
        storage.remove(new_key)
        raise HTTPException(503, "AVATAR_STORAGE_UNAVAILABLE") from error
    except (HTTPException, DatabaseError):
        if not new_key:
            raise
        committed = _references_avatar(kind, profile_id, new_key) if updated else False
        if committed is not True:
            if committed is False:
                storage.remove(new_key)
            raise
    if previous:
        storage.remove(previous)
    return {"avatarUrl": avatar_url(new_key, kind, profile_id)}


def _references_avatar(kind: Kind, profile_id: UUID, key: str) -> bool | None:
    """Check the committed reference if the connection failed during commit."""
    try:
        with transaction() as db:
            row = db.execute(
                sql.SQL("SELECT avatar_url FROM {} WHERE id=%s FOR UPDATE").format(_TABLES[kind]),
                (profile_id,),
            ).fetchone()
    except DatabaseError:
        log.warning("Could not verify avatar reference after a commit error: %s", key, exc_info=True)
        return None
    return row is not None and row["avatar_url"] == key


def _read(value, kind: Kind, profile_id: UUID) -> Response:
    key = managed_key(value, kind, profile_id)
    if key is None:
        raise HTTPException(404, "AVATAR_NOT_FOUND")
    try:
        payload = storage.read(key, _MAX_BYTES)
    except storage.StorageError as error:
        raise HTTPException(503, "AVATAR_STORAGE_UNAVAILABLE") from error
    return Response(payload, media_type="image/jpeg", headers=_HEADERS)


@router.get("/auth/me/avatar", response_class=Response)
def account_avatar(actor: UUID = Depends(current_user_id)):
    with transaction() as db:
        row = db.execute(
            "SELECT avatar_url FROM account.users WHERE id=%s AND status='active'", (actor,),
        ).fetchone()
    return _read(row["avatar_url"] if row else None, "account", actor)


@router.put("/auth/me/avatar")
def upload_account_avatar(file: UploadFile = File(), actor: UUID = Depends(current_user_id)):
    return _replace("account", actor, actor, file)


@router.delete("/auth/me/avatar")
def delete_account_avatar(actor: UUID = Depends(current_user_id)):
    return _replace("account", actor, actor, None)


@router.get("/children/{child_id}/avatar", response_class=Response)
def child_avatar(child_id: UUID, actor: UUID = Depends(current_user_id)):
    with transaction() as db:
        row = db.execute(
            """SELECT c.avatar_url FROM child.children c
               WHERE c.id=%s AND c.deleted_at IS NULL AND (
                   c.owner_user_id=%s OR EXISTS (
                       SELECT 1 FROM child.child_members m
                       WHERE m.child_id=c.id AND m.user_id=%s AND m.status='active'
                   )
               )""",
            (child_id, actor, actor),
        ).fetchone()
    return _read(row["avatar_url"] if row else None, "child", child_id)


@router.put("/children/{child_id}/avatar")
def upload_child_avatar(child_id: UUID, file: UploadFile = File(),
                        actor: UUID = Depends(current_user_id)):
    return _replace("child", child_id, actor, file)


@router.delete("/children/{child_id}/avatar")
def delete_child_avatar(child_id: UUID, actor: UUID = Depends(current_user_id)):
    return _replace("child", child_id, actor, None)
