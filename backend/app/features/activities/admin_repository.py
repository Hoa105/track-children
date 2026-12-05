"""PostgreSQL persistence for the activity catalog administered from the web."""

from .entities import Activity, ActivityGroup, ActivityMedia, ActivityStep


_GROUP_SELECT = """
    SELECT g.id, g.code, g.name, g.description, g.emoji, g.tint_hex, g.detail_kind, g.sort_order, g.is_active,
           count(a.id) AS activity_count,
           count(a.id) FILTER (WHERE a.status = 'published') AS published_count
    FROM activity.activity_groups g
    LEFT JOIN activity.activities a ON a.group_id = g.id
"""


def get_group(cur, group_id):
    cur.execute(_GROUP_SELECT + " WHERE g.id = %s GROUP BY g.id", (group_id,))
    return cur.fetchone()


def list_groups(cur):
    cur.execute(_GROUP_SELECT + " GROUP BY g.id ORDER BY g.sort_order, g.id")
    return cur.fetchall()


def insert_group(cur, entry: ActivityGroup, columns):
    values = {name: getattr(entry, name) for name in columns}
    cur.execute(
        f"INSERT INTO {entry.table} ({', '.join(values)}) "
        f"VALUES ({', '.join(f'%({name})s' for name in values)}) RETURNING id",
        values,
    )
    return cur.fetchone()["id"]


def update_group(cur, entry: ActivityGroup, columns):
    _update(cur, entry, columns, extra_assignments=("updated_at = now()",))


def list_activities(cur):
    cur.execute("""
        SELECT a.id, a.title, a.group_id, g.name AS group_name, a.status, a.age_from_months,
               a.age_to_months, a.duration_minutes, a.thumbnail_url, a.updated_at,
               (SELECT count(*) FROM activity.activity_steps s WHERE s.activity_id = a.id) AS step_count,
               (SELECT count(*) FROM activity.activity_media m WHERE m.activity_id = a.id) AS media_count
        FROM activity.activities a
        LEFT JOIN activity.activity_groups g ON g.id = a.group_id
        ORDER BY a.age_from_months, a.age_to_months, a.title
        """)
    return cur.fetchall()


def get_activity(cur, activity_id):
    cur.execute(
        """
        SELECT id, title, summary, content, group_id, status, age_from_months, age_to_months,
               duration_minutes, materials, coalesce(material_items, '{}') AS material_items, goal,
               safety_note, needs_adult, lyrics, thumbnail_url, kdst_item, published_at, created_at,
               updated_at
        FROM activity.activities WHERE id = %s
        """,
        (str(activity_id),),
    )
    return cur.fetchone()


def get_steps(cur, activity_id):
    cur.execute(
        """
        SELECT step_number AS number, title, instruction, image_url
        FROM activity.activity_steps WHERE activity_id = %s ORDER BY step_number
        """,
        (str(activity_id),),
    )
    return cur.fetchall()


def get_activity_media(cur, activity_id):
    cur.execute(
        """
        SELECT id, media_type, url, caption, sort_order
        FROM activity.activity_media WHERE activity_id = %s ORDER BY sort_order, id
        """,
        (str(activity_id),),
    )
    return cur.fetchall()


def insert_activity(cur, entry: Activity):
    cur.execute(
        """INSERT INTO activity.activities
           (title, group_id, age_from_months, age_to_months, content, activity_type, status, needs_adult)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (entry.title, entry.group_id, entry.age_from_months, entry.age_to_months, entry.content,
         entry.activity_type, entry.status, entry.needs_adult),
    )
    return cur.fetchone()["id"]


def update_activity(cur, entry: Activity, columns, *, first_publish):
    extra = ("published_at = now()", "updated_at = now()") if first_publish else ("updated_at = now()",)
    _update(cur, entry, columns, extra_assignments=extra)


def _update(cur, entry: Activity | ActivityGroup | ActivityMedia, columns, extra_assignments=()):
    values = {name: getattr(entry, name) for name in columns}
    assignments = [f"{name} = %({name})s" for name in values]
    assignments.extend(extra_assignments)
    cur.execute(
        f"UPDATE {entry.table} SET {', '.join(assignments)} WHERE id = %(_id)s",
        {**values, "_id": entry.id if isinstance(entry, ActivityGroup) else str(entry.id)},
    )


def update_step(cur, entry: ActivityStep):
    cur.execute(
        """
        UPDATE activity.activity_steps SET title = %s, instruction = %s, image_url = %s
        WHERE activity_id = %s AND step_number = %s
        """,
        (entry.title, entry.instruction, entry.image_url, str(entry.activity_id), entry.step_number),
    )


def insert_step(cur, entry: ActivityStep):
    cur.execute(
        """
        INSERT INTO activity.activity_steps (title, instruction, image_url, activity_id, step_number)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (entry.title, entry.instruction, entry.image_url, str(entry.activity_id), entry.step_number),
    )


def remove_trailing_steps(cur, activity: Activity, last_step: int):
    cur.execute(
        "DELETE FROM activity.activity_steps WHERE activity_id = %s AND step_number > %s",
        (str(activity.id), last_step),
    )


def touch_activity(cur, activity: Activity):
    cur.execute("UPDATE activity.activities SET updated_at = now() WHERE id = %s", (str(activity.id),))


def insert_media(cur, entry: ActivityMedia):
    cur.execute(
        """INSERT INTO activity.activity_media (activity_id, media_type, url, caption, sort_order)
           SELECT %s, %s, %s, %s, coalesce(max(sort_order) + 1, 0)
           FROM activity.activity_media WHERE activity_id = %s RETURNING id""",
        (str(entry.activity_id), entry.media_type, entry.url, entry.caption, str(entry.activity_id)),
    )
    return cur.fetchone()["id"]


def set_default_thumbnail(cur, activity: Activity):
    cur.execute(
        """UPDATE activity.activities SET thumbnail_url = coalesce(thumbnail_url, %s),
           updated_at = now() WHERE id = %s""",
        (activity.thumbnail_url, str(activity.id)),
    )


def get_media(cur, media_id):
    cur.execute("SELECT * FROM activity.activity_media WHERE id = %s", (str(media_id),))
    return cur.fetchone()


def update_media(cur, entry: ActivityMedia, columns):
    _update(cur, entry, columns)


def delete_media(cur, entry: ActivityMedia):
    cur.execute("DELETE FROM activity.activity_media WHERE id = %s", (str(entry.id),))
    cur.execute(
        "UPDATE activity.activity_steps SET image_url = NULL WHERE activity_id = %s AND image_url = %s",
        (str(entry.activity_id), entry.url),
    )
    cur.execute(
        """
        UPDATE activity.activities a SET updated_at = now(),
            thumbnail_url = CASE WHEN a.thumbnail_url = %(url)s THEN
                (SELECT m.url FROM activity.activity_media m WHERE m.activity_id = a.id
                 ORDER BY m.sort_order, m.id LIMIT 1)
                ELSE a.thumbnail_url END
        WHERE a.id = %(id)s
        """,
        {"url": entry.url, "id": str(entry.activity_id)},
    )
