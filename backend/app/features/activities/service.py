"""Business rules for mobile activity content, progress and favorites."""

from uuid import UUID

from psycopg2.extensions import connection as Connection

from . import repository
from .entities import ActivityFavorite, ChildActivityProgress

# child_member_permissions.data_scope cho "Đã làm" (F23)
SCOPE = "activities"

# Mục đã trả riêng qua steps / lyrics nên bỏ khỏi sections
_SKIPPED_SECTIONS = {"Các bước thực hiện", "Lời bài hát / đồng dao"}


class ActivityNotFound(Exception):
    """No published activity matches the requested ID."""


def list_groups(conn: Connection, *, repo=repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_groups(cur)


def list_activities(
    conn: Connection, group: str | None, age_months: int | None, *, repo=repository,
) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_activities(cur, group, age_months)


def get_activity(conn: Connection, activity_id: UUID, *, repo=repository) -> dict:
    with conn.cursor() as cur:
        activity = repo.get_activity(cur, activity_id)
        if activity is None:
            raise ActivityNotFound
        steps = repo.list_steps(cur, activity_id)
        media = repo.list_media(cur, activity_id)
    return {**activity, "sections": parse_sections(activity.pop("content")), "steps": steps, "media": media}


def _require_published(repo, cur, activity_id: UUID) -> None:
    if not repo.is_published(cur, activity_id):
        raise ActivityNotFound


def list_progress(conn: Connection, child_id: UUID, *, repo=repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_progress(cur, child_id)


def set_progress(
    conn: Connection, child_id: UUID, activity_id: UUID, user_id: UUID, done: bool,
    *, legacy_import: bool = False, repo=repository,
) -> list[dict]:
    """Đánh dấu hoặc bỏ đánh dấu hoạt động đã làm."""
    progress = ChildActivityProgress(child_id, activity_id, updated_by=user_id)
    with conn, conn.cursor() as cur:
        _require_published(repo, cur, activity_id)
        repo.set_progress(cur, progress, done, legacy_import=legacy_import and done)
    return list_progress(conn, child_id, repo=repo)


def list_favorites(conn: Connection, user_id: UUID, *, repo=repository) -> list[UUID]:
    with conn.cursor() as cur:
        return repo.list_favorites(cur, user_id)


def set_favorite(
    conn: Connection, user_id: UUID, activity_id: UUID, favorite: bool,
    *, legacy_import: bool = False, repo=repository,
) -> list[UUID]:
    entry = ActivityFavorite(user_id, activity_id)
    with conn, conn.cursor() as cur:
        if favorite:
            _require_published(repo, cur, activity_id)
        repo.set_favorite(cur, entry, favorite, legacy_import=legacy_import and favorite)
    return list_favorites(conn, user_id, repo=repo)


def parse_sections(content: str) -> list[dict]:
    """Tách content markdown theo tiêu đề `## `; bỏ phần mở đầu, trích dẫn và dòng nguồn."""
    sections = []
    for chunk in ("\n" + content).split("\n## ")[1:]:
        title, _, body = chunk.partition("\n")
        paragraphs = [
            p for p in body.strip().split("\n\n") if p and not p.startswith(">") and not p.startswith("_Nguồn")
        ]
        if title.strip() not in _SKIPPED_SECTIONS and paragraphs:
            sections.append({"title": title.strip(), "body": "\n\n".join(paragraphs)})
    return sections
