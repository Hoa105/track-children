from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Path, Request, Response, UploadFile, status
from fastapi.routing import APIRoute
from psycopg2.extensions import connection as Connection

from app.core.database import get_db
from app.core.config import settings
from app.features.auth.dependencies import current_user_id
from app.features.diary import repository, service
from app.features.diary.schema import DiaryEntry, DiaryEntryIn, DiaryMedia, MediaUrl
from app.shared import storage
from app.shared.access import require_child_access

_ERROR_STATUS = {
    service.DiaryErrorKind.NOT_FOUND: 404,
    service.DiaryErrorKind.GONE: 410,
    service.DiaryErrorKind.UNSUPPORTED_MEDIA: 415,
    service.DiaryErrorKind.TOO_LARGE: 413,
    service.DiaryErrorKind.CONFLICT: 409,
    service.DiaryErrorKind.UNAVAILABLE: 503,
}


class DiaryRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def translate_error(request):
            try:
                return await handle(request)
            except service.DiaryError as error:
                raise HTTPException(_ERROR_STATUS[error.kind], str(error)) from error

        return translate_error


def get_diary_repository():
    return repository


DiaryRepository = Annotated[object, Depends(get_diary_repository)]
router = APIRouter(tags=["diary"], route_class=DiaryRoute)

EntryId = Path(min_length=1, max_length=80, description="id nhật ký do mobile sinh")


def media_base(request: Request) -> str:
    """Gốc URL link tải: cùng host mobile dùng để gọi backend (xem storage.public_base)."""
    return storage.public_base(request.headers.get("host"))


@router.get("/children/{child_id}/diary/entries", response_model=list[DiaryEntry])
def get_entries(
    child_id: UUID,
    repo: DiaryRepository,
    user_id: UUID = Depends(current_user_id),
    base_url: str = Depends(media_base),
    conn: Connection = Depends(get_db),
):
    """Nhật ký của bé, mới nhất trước (không gồm nhật ký đã xóa)."""
    require_child_access(conn, child_id, user_id, service.SCOPE, "view")
    return service.list_entries(conn, child_id, base_url, repo=repo)


@router.put("/children/{child_id}/diary/entries/{entry_id}", response_model=DiaryEntry)
def put_entry(
    child_id: UUID,
    body: DiaryEntryIn,
    repo: DiaryRepository,
    entry_id: str = EntryId,
    user_id: UUID = Depends(current_user_id),
    base_url: str = Depends(media_base),
    conn: Connection = Depends(get_db),
):
    """Thêm hoặc sửa một nhật ký. 410 nếu nhật ký đã bị xóa.

    File đã tải lên mà không còn trong `media` bị xóa khỏi MinIO.
    """
    require_child_access(conn, child_id, user_id, service.SCOPE, "edit")
    return service.save_entry(conn, child_id, user_id, entry_id, body, base_url, repo=repo)


@router.delete(
    "/children/{child_id}/diary/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_entry(
    child_id: UUID,
    repo: DiaryRepository,
    entry_id: str = EntryId,
    user_id: UUID = Depends(current_user_id),
    conn: Connection = Depends(get_db),
):
    require_child_access(conn, child_id, user_id, service.SCOPE, "edit")
    service.delete_entry(conn, child_id, user_id, entry_id, repo=repo)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/children/{child_id}/diary/entries/{entry_id}/media/{media_id}", response_model=DiaryMedia
)
def put_media(
    child_id: UUID,
    media_id: UUID,
    file: Annotated[UploadFile, File(description="Ảnh hoặc video")],
    repo: DiaryRepository,
    entry_id: str = EntryId,
    user_id: UUID = Depends(current_user_id),
    base_url: str = Depends(media_base),
    conn: Connection = Depends(get_db),
):
    """Tải ảnh / video của nhật ký lên MinIO (lưu nhật ký trước). Gửi lại cùng id thì ghi đè."""
    require_child_access(conn, child_id, user_id, service.SCOPE, "edit")
    return service.upload_media(
        conn, child_id, entry_id, media_id, file, base_url,
        image_max_mb=settings.diary_image_max_mb, video_max_mb=settings.diary_video_max_mb, repo=repo,
    )


@router.get(
    "/children/{child_id}/diary/entries/{entry_id}/media/{media_id}/url", response_model=MediaUrl
)
def get_media_url(
    child_id: UUID,
    media_id: UUID,
    repo: DiaryRepository,
    entry_id: str = EntryId,
    user_id: UUID = Depends(current_user_id),
    base_url: str = Depends(media_base),
    conn: Connection = Depends(get_db),
):
    """Link tải mới cho file (link trong danh sách nhật ký hết hạn sau MEDIA_URL_TTL_MINUTES)."""
    require_child_access(conn, child_id, user_id, service.SCOPE, "view")
    return service.media_url(conn, child_id, entry_id, media_id, base_url, repo=repo)
