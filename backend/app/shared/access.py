"""Resource access checks shared by API features."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException, status
from psycopg2.extensions import connection as Connection

from app.shared import access_repository

AccessLevel = Literal["view", "edit"]


def require_child_access(
    conn: Connection, child_id: UUID, user_id: UUID, scope: str, level: AccessLevel, *,
    repository=access_repository,
) -> dict:
    """Chủ hồ sơ có toàn quyền; người được chia sẻ theo child_member_permissions (F23.2).

    Trả về dòng child.children. Không có quyền xem -> 404 để không lộ hồ sơ tồn tại.
    """
    with conn.cursor() as cur:
        row = repository.child_access(cur, child_id, user_id, scope)
    if row is None or row["access"] == "none":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy hồ sơ trẻ")
    if level == "edit" and row["access"] != "edit":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bạn chỉ có quyền xem mục này")
    return row


# Compatibility exports for existing protected mobile routes.
from app.features.auth.dependencies import AuthenticationRequired, require_user
