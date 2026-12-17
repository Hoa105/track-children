"""Remove private media from server-controlled namespaces of deleted children."""

import re
from uuid import uuid4

from app.core.database import transaction
from app.shared import storage
from app.shared.avatar_refs import managed_key

_DIARY_NAME = re.compile(
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    r"\.(?:jpg|jpeg|png|webp|heic|heif|gif|mp4|mov|m4v|3gp|webm|mkv)"
)


def _shared(db, child_id, key: str) -> bool:
    return db.execute(
        """
        SELECT EXISTS (
            SELECT FROM diary.diary_media m
            JOIN diary.diary_entries e ON e.id = m.entry_id
            WHERE m.storage_key = %(key)s AND e.child_id <> %(child)s
            UNION ALL
            SELECT FROM child.children
            WHERE avatar_url = %(key)s AND id <> %(child)s
            UNION ALL
            SELECT FROM account.users WHERE avatar_url = %(key)s
        ) AS shared
        """,
        {"child": child_id, "key": key},
    ).fetchone()["shared"]


def _delete_media(connect, media_storage, child_id) -> None:
    journal = f"diary/{child_id}/"
    avatars = f"avatars/child/{child_id}/"
    keys = [
        key for key in media_storage.list_prefix(journal)
        if key.startswith(journal) and _DIARY_NAME.fullmatch(key.removeprefix(journal))
    ]
    keys.extend(
        key for key in media_storage.list_prefix(avatars) if managed_key(key, "child", child_id)
    )
    for key in keys:
        with connect() as db:
            shared = _shared(db, child_id, key)
        if not shared:
            media_storage.remove_required(key)


def deliver_one(connect=transaction, media_storage=storage) -> bool:
    lease = uuid4()
    with connect() as db:
        task = db.execute(
            """
            UPDATE child.media_cleanup
            SET lease_id = %s, available_at = now() + interval '1 minute', attempts = attempts + 1
            WHERE child_id = (
                SELECT child_id FROM child.media_cleanup
                WHERE status <> 'done' AND available_at <= now()
                ORDER BY available_at, child_id FOR UPDATE SKIP LOCKED LIMIT 1
            )
            RETURNING child_id, attempts
            """,
            (lease,),
        ).fetchone()
    if task is None:
        return False

    child_id = task["child_id"]
    try:
        _delete_media(connect, media_storage, child_id)
    except storage.StorageError:
        delay = min(3600, 5 * 2 ** min(10, task["attempts"] - 1))
        with connect() as db:
            db.execute(
                """UPDATE child.media_cleanup SET status = 'failed', lease_id = NULL,
                   available_at = now() + %s * interval '1 second'
                   WHERE child_id = %s AND lease_id = %s""",
                (delay, child_id, lease),
            )
    else:
        with connect() as db:
            db.execute(
                """UPDATE child.media_cleanup SET status = 'done', lease_id = NULL, completed_at = now()
                   WHERE child_id = %s AND lease_id = %s""",
                (child_id, lease),
            )
    return True
