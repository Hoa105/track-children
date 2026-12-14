"""PostgreSQL persistence for diary entries, domain links and media."""

from uuid import UUID

from psycopg2.extras import Json
from app.shared.entities import DevelopmentalDomain

from .entities import (
    DiaryEntry,
    DiaryEntryDeletion,
    DiaryEntryDomainReplacement,
    DiaryMedia,
    DiaryMediaSelection,
)


_SELECT = """
    SELECT e.id AS pk,
           coalesce(e.client_ref, e.id::text) AS id,
           coalesce(e.entry_at, e.entry_date::timestamp) AS date,
           coalesce(e.content, e.title, '') AS note,
           e.mood, e.activity_ref AS activity_id, e.activity_name,
           e.video_insight AS insight, e.updated_at,
           coalesce(array_agg(d.code ORDER BY d.sort_order) FILTER (WHERE d.code IS NOT NULL),
                    '{}') AS domains
    FROM diary.diary_entries e
    LEFT JOIN diary.diary_entry_domains ed ON ed.entry_id = e.id
    LEFT JOIN criteria.developmental_domains d ON d.id = ed.domain_id
"""


def media_for_entries(cur, entry_ids):
    cur.execute(
        """
        SELECT m.id, m.entry_id, m.media_type, m.storage_key, m.size_bytes
        FROM diary.diary_media m
        JOIN diary.diary_entries e ON e.id = m.entry_id
        WHERE m.entry_id = ANY(%s::uuid[]) AND m.status = 'ready' AND m.storage_key IS NOT NULL
        ORDER BY array_position(e.media_order, m.id) NULLS LAST, m.created_at
        """,
        ([str(pk) for pk in entry_ids],),
    )
    return cur.fetchall()


def entry_id_for_ref(cur, child_id: UUID, client_ref: str):
    cur.execute(
        """
        SELECT id FROM diary.diary_entries
        WHERE child_id = %s AND client_ref = %s AND deleted_at IS NULL
        """,
        (str(child_id), client_ref),
    )
    row = cur.fetchone()
    return row["id"] if row else None


def lock_active_child(cur, child_id: UUID) -> bool:
    cur.execute("SELECT id FROM child.children WHERE id = %s AND deleted_at IS NULL FOR SHARE", (str(child_id),))
    return cur.fetchone() is not None


def list_entries(cur, child_id: UUID):
    cur.execute(
        f"""{_SELECT}
        WHERE e.child_id = %s AND e.deleted_at IS NULL
        GROUP BY e.id
        ORDER BY date DESC, e.created_at DESC
        """,
        (str(child_id),),
    )
    return cur.fetchall()


def upsert_entry(cur, entry: DiaryEntry):
    cur.execute(
        """
        INSERT INTO diary.diary_entries
            (child_id, client_ref, author_id, content, mood, entry_at, entry_date,
             activity_id, activity_ref, activity_name, video_insight, media_order)
        VALUES (%(child)s, %(ref)s, %(user)s, %(note)s, %(mood)s, %(at)s, %(at)s::date,
                (SELECT id FROM activity.activities WHERE id::text = %(activity)s),
                %(activity)s, %(activity_name)s, %(insight)s, %(media)s::uuid[])
        ON CONFLICT (child_id, client_ref) WHERE client_ref IS NOT NULL DO UPDATE
        SET content = EXCLUDED.content, mood = EXCLUDED.mood,
            entry_at = EXCLUDED.entry_at, entry_date = EXCLUDED.entry_date,
            activity_id = EXCLUDED.activity_id, activity_ref = EXCLUDED.activity_ref,
            activity_name = EXCLUDED.activity_name, video_insight = EXCLUDED.video_insight,
            media_order = EXCLUDED.media_order, updated_by = %(user)s, updated_at = now()
        WHERE diary_entries.deleted_at IS NULL
        RETURNING id
        """,
        {
            "child": str(entry.child_id),
            "ref": entry.client_ref,
            "user": str(entry.author_id),
            "note": entry.content,
            "mood": entry.mood,
            "at": entry.entry_at,
            "activity": entry.activity_ref,
            "activity_name": entry.activity_name,
            "insight": None if entry.video_insight is None else Json(entry.video_insight),
            "media": [str(media_id) for media_id in entry.media_order],
        },
    )
    row = cur.fetchone()
    return row["id"] if row else None


def domain_ids(cur, codes):
    cur.execute(f"SELECT id FROM {DevelopmentalDomain.table} WHERE code = ANY(%s)", (list(codes),))
    return [row["id"] for row in cur.fetchall()]


def replace_domains(cur, replacement: DiaryEntryDomainReplacement):
    cur.execute(
        "DELETE FROM diary.diary_entry_domains WHERE entry_id = %s", (replacement.entry_id,),
    )
    if replacement.links:
        cur.executemany(
            "INSERT INTO diary.diary_entry_domains (entry_id, domain_id) VALUES (%s, %s)",
            [(link.entry_id, link.domain_id) for link in replacement.links],
        )


def prune_media(cur, selection: DiaryMediaSelection):
    cur.execute(
        """
        DELETE FROM diary.diary_media
        WHERE entry_id = %s AND NOT (id = ANY(%s::uuid[]))
        RETURNING storage_key
        """,
        (selection.entry_id, [str(media_id) for media_id in selection.keep]),
    )
    return [row["storage_key"] for row in cur.fetchall() if row["storage_key"]]


def get_entry(cur, entry_id: UUID):
    cur.execute(f"{_SELECT} WHERE e.id = %s GROUP BY e.id", (entry_id,))
    return cur.fetchone()


def begin_upload(cur, media: DiaryMedia) -> bool:
    cur.execute(
        """
        INSERT INTO diary.diary_media
            (id, entry_id, media_type, storage_key, content_type, status)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE
        SET media_type = EXCLUDED.media_type, storage_key = EXCLUDED.storage_key,
            content_type = EXCLUDED.content_type, status = EXCLUDED.status
        WHERE diary_media.entry_id = EXCLUDED.entry_id
        RETURNING id
        """,
        (str(media.id), media.entry_id, media.media_type, media.storage_key, media.content_type, media.status),
    )
    return cur.fetchone() is not None


def mark_upload_failed(cur, media: DiaryMedia):
    cur.execute("UPDATE diary.diary_media SET status = %s WHERE id = %s", (media.status, str(media.id)))


def mark_upload_ready(cur, media: DiaryMedia):
    cur.execute(
        """
        UPDATE diary.diary_media SET status = %s, size_bytes = %s
        WHERE id = %s
        RETURNING id, media_type, storage_key, size_bytes
        """,
        (media.status, media.size_bytes, str(media.id)),
    )
    return cur.fetchone()


def ready_media_key(cur, entry_id: UUID, media_id: UUID):
    cur.execute(
        """
        SELECT storage_key FROM diary.diary_media
        WHERE id = %s AND entry_id = %s AND status = 'ready' AND storage_key IS NOT NULL
        """,
        (str(media_id), entry_id),
    )
    row = cur.fetchone()
    return row["storage_key"] if row else None


def soft_delete_entry(cur, target: DiaryEntryDeletion):
    cur.execute(
        """
        UPDATE diary.diary_entries
        SET deleted_at = now(), deleted_by = %s
        WHERE child_id = %s AND client_ref = %s AND deleted_at IS NULL
        RETURNING id
        """,
        (str(target.deleted_by), str(target.child_id), target.client_ref),
    )
    row = cur.fetchone()
    return row["id"] if row else None


def mark_media_deleted(cur, selection: DiaryMediaSelection):
    cur.execute(
        """
        UPDATE diary.diary_media SET status = 'deleted'
        WHERE entry_id = %s AND storage_key IS NOT NULL
        RETURNING storage_key
        """,
        (selection.entry_id,),
    )
    return [row["storage_key"] for row in cur.fetchall()]
