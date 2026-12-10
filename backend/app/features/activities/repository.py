"""SQL for mobile activity content, progress and favorites."""

from uuid import UUID

from .entities import ActivityFavorite, ChildActivityProgress

_SUMMARY_COLUMNS = """
    a.id, g.code AS group_code, a.title, a.summary, a.age_from_months, a.age_to_months,
    a.duration_minutes, a.thumbnail_url
"""



def list_groups(cur):
    cur.execute(
        """
        SELECT g.code, g.name, g.description, g.emoji, g.tint_hex,
               count(a.id) FILTER (WHERE a.status = 'published') AS activity_count
        FROM activity.activity_groups g
        LEFT JOIN activity.activities a ON a.group_id = g.id
        WHERE g.is_active
        GROUP BY g.id
        ORDER BY g.sort_order, g.id
        """
    )
    return cur.fetchall()


def list_activities(cur, group: str | None, age_months: int | None):
    cur.execute(
        f"""
        SELECT {_SUMMARY_COLUMNS}
        FROM activity.activities a
        LEFT JOIN activity.activity_groups g ON g.id = a.group_id
        WHERE a.status = 'published'
          AND (%(group)s::text IS NULL OR g.code = %(group)s)
          AND (%(age)s::int IS NULL OR %(age)s BETWEEN a.age_from_months AND a.age_to_months)
        ORDER BY a.age_from_months, a.age_to_months, a.title
        """,
        {"group": group, "age": age_months},
    )
    return cur.fetchall()


def get_activity(cur, activity_id: UUID):
    cur.execute(
        f"""
        SELECT {_SUMMARY_COLUMNS}, a.goal, a.materials, coalesce(a.material_items, '{{}}') AS material_items,
               a.needs_adult, a.lyrics, a.content
        FROM activity.activities a
        LEFT JOIN activity.activity_groups g ON g.id = a.group_id
        WHERE a.id = %s AND a.status = 'published'
        """,
        (str(activity_id),),
    )
    return cur.fetchone()


def list_steps(cur, activity_id: UUID):
    cur.execute(
        """
        SELECT step_number AS number, title, instruction, image_url
        FROM activity.activity_steps WHERE activity_id = %s ORDER BY step_number
        """,
        (str(activity_id),),
    )
    return cur.fetchall()


def list_media(cur, activity_id: UUID):
    cur.execute(
        """
        SELECT media_type, url, caption
        FROM activity.activity_media WHERE activity_id = %s ORDER BY sort_order, id
        """,
        (str(activity_id),),
    )
    return cur.fetchall()


def is_published(cur, activity_id: UUID) -> bool:
    cur.execute(
        "SELECT 1 FROM activity.activities WHERE id = %s AND status = 'published'",
        (str(activity_id),),
    )
    return cur.fetchone() is not None


def list_progress(cur, child_id: UUID):
    cur.execute(
        """
        SELECT activity_id, status, completed_at
        FROM activity.child_activity_progress
        WHERE child_id = %s AND NOT is_cleared
        ORDER BY completed_at DESC NULLS LAST
        """,
        (str(child_id),),
    )
    return cur.fetchall()


def set_progress(cur, progress: ChildActivityProgress, done: bool, *, legacy_import: bool):
    cur.execute(
        """
        INSERT INTO activity.child_activity_progress AS progress
            (child_id, activity_id, status, completed_at, updated_by, is_cleared)
        VALUES (%s, %s, %s, CASE WHEN %s THEN now() END, %s, %s)
        ON CONFLICT (child_id, activity_id) DO UPDATE
        SET status = EXCLUDED.status,
            completed_at = CASE WHEN EXCLUDED.is_cleared THEN NULL
                                ELSE coalesce(progress.completed_at, EXCLUDED.completed_at) END,
            is_cleared = EXCLUDED.is_cleared,
            updated_by = EXCLUDED.updated_by, updated_at = now()
        WHERE NOT %s
        """,
        (str(progress.child_id), str(progress.activity_id), "done" if done else "in_progress",
         done, str(progress.updated_by), not done, legacy_import),
    )


def list_favorites(cur, user_id: UUID):
    cur.execute(
        """
        SELECT activity_id FROM activity.activity_favorites
        WHERE user_id = %s AND is_favorite ORDER BY created_at DESC
        """,
        (str(user_id),),
    )
    return [r["activity_id"] for r in cur.fetchall()]


def set_favorite(cur, favorite: ActivityFavorite, active: bool, *, legacy_import: bool):
    cur.execute(
        """
        INSERT INTO activity.activity_favorites AS favorites (user_id, activity_id, is_favorite)
        SELECT %s, id, %s FROM activity.activities WHERE id = %s
        ON CONFLICT (user_id, activity_id) DO UPDATE
        SET is_favorite = EXCLUDED.is_favorite,
            created_at = CASE WHEN EXCLUDED.is_favorite AND NOT favorites.is_favorite
                              THEN now() ELSE favorites.created_at END
        WHERE NOT %s
        """,
        (str(favorite.user_id), active, str(favorite.activity_id), legacy_import),
    )


def kdst_item(cur, activity_id: UUID) -> str | None:
    cur.execute("SELECT kdst_item FROM activity.activities WHERE id = %s", (str(activity_id),))
    row = cur.fetchone()
    return row["kdst_item"] if row else None
