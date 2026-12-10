"""PostgreSQL persistence for the inbox, preferences and reminder delivery."""

from psycopg2.extras import Json

from app.features.growth.entities import GrowthReminderSetting

from .entities import (
    DeviceToken,
    DeviceTokenForUser,
    Notification,
    NotificationEvent,
    NotificationPreferences,
    NotificationReadSelection,
    PendingPushNotifications,
    PushOutboxEntry,
    ScopedNotifications,
    UnregisteredDevice,
)


ACCESS = """(n.child_id IS NULL OR EXISTS (
 SELECT 1 FROM child.children c WHERE c.id=n.child_id AND c.deleted_at IS NULL
 AND (c.owner_user_id=n.user_id OR EXISTS (
 SELECT 1 FROM child.child_members m JOIN child.child_member_permissions p ON p.member_id=m.id
 WHERE m.child_id=c.id AND m.user_id=n.user_id AND m.status='active'
 AND p.data_scope=n.scope AND p.access_level IN ('view','edit')))))"""


def emit(cur, entry: Notification, type_code: str):
    cur.execute(
        """INSERT INTO notification.notifications
           (user_id,type_id,title,body,target_type,target_id,data,child_id,scope,event_key)
           SELECT %s,id,%s,%s,%s,%s,%s::jsonb,%s,%s,%s FROM notification.notification_types
           WHERE code=%s AND is_enabled ON CONFLICT(event_key) DO UPDATE SET resolved_at=NULL""",
        (str(entry.user_id), entry.title, entry.body, entry.target_type, entry.target_id,
         Json(entry.data), str(entry.child_id), entry.scope, entry.event_key, type_code),
    )


def get_preferences(cur, user_id):
    cur.execute("SELECT * FROM notification.preferences WHERE user_id=%s", (str(user_id),))
    return cur.fetchone()


def upsert_preferences(cur, entry: NotificationPreferences):
    cur.execute(
        """INSERT INTO notification.preferences
           (user_id,push_enabled,timezone_offset,send_hour,send_minute,growth_interval_days)
           VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(user_id) DO UPDATE SET push_enabled=excluded.push_enabled,
           timezone_offset=excluded.timezone_offset,send_hour=excluded.send_hour,
           send_minute=excluded.send_minute,growth_interval_days=excluded.growth_interval_days""",
        (str(entry.user_id), entry.push_enabled, entry.timezone_offset, entry.send_hour,
         entry.send_minute, entry.growth_interval_days),
    )


def accessible_children(cur, user_id):
    cur.execute(
        """SELECT DISTINCT c.* FROM child.children c
           LEFT JOIN child.child_members m ON m.child_id=c.id AND m.user_id=%s AND m.status='active'
           WHERE c.deleted_at IS NULL AND (c.owner_user_id=%s OR m.id IS NOT NULL)""",
        (str(user_id), str(user_id)),
    )
    return cur.fetchall()


def can_edit(cur, target: ScopedNotifications):
    cur.execute(
        """SELECT 1 FROM child.children c WHERE c.id=%s AND
           (c.owner_user_id=%s OR EXISTS(SELECT 1 FROM child.child_members m
           JOIN child.child_member_permissions p ON p.member_id=m.id
           WHERE m.child_id=c.id AND m.user_id=%s AND m.status='active'
             AND p.data_scope=%s AND p.access_level='edit'))""",
        (str(target.child_id), str(target.user_id), str(target.user_id), target.scope),
    )
    return cur.fetchone() is not None


def resolve_assessments(cur, target: ScopedNotifications, active_prefix: str, resolve_all: bool):
    cur.execute(
        """UPDATE notification.notifications SET resolved_at=coalesce(resolved_at,now())
           WHERE user_id=%s AND child_id=%s AND scope=%s AND (event_key NOT LIKE %s OR %s)""",
        (str(target.user_id), str(target.child_id), target.scope, active_prefix + "%", resolve_all),
    )


def resolve_event(cur, target: NotificationEvent):
    cur.execute(
        "UPDATE notification.notifications SET resolved_at=coalesce(resolved_at,now()) WHERE event_key=%s",
        (target.key,),
    )


def resolve_growth(cur, target: ScopedNotifications):
    cur.execute(
        """UPDATE notification.notifications SET resolved_at=coalesce(resolved_at,now())
           WHERE user_id=%s AND child_id=%s AND scope=%s""",
        (str(target.user_id), str(target.child_id), target.scope),
    )


def resolve_growth_metric(cur, target: ScopedNotifications, metric, *, current_dates=None):
    sql = """UPDATE notification.notifications SET resolved_at=coalesce(resolved_at,now())
             WHERE user_id=%s AND child_id=%s AND scope=%s AND data->>'metric'=%s"""
    params = (str(target.user_id), str(target.child_id), target.scope, metric)
    if current_dates is not None:
        sql += " AND (data->>'last_measured_on' IS DISTINCT FROM %s OR data->>'due_on' IS DISTINCT FROM %s)"
        params += current_dates
    cur.execute(sql, params)


def growth_setting(cur, child_id, user_id, metric):
    cur.execute("SELECT * FROM growth.reminder_settings WHERE child_id=%s AND user_id=%s AND metric=%s",
                (str(child_id), str(user_id), metric))
    return cur.fetchone()


def growth_settings_for_child(cur, child_id, user_id):
    cur.execute(
        "SELECT * FROM growth.reminder_settings WHERE child_id=%s AND user_id=%s",
        (str(child_id), str(user_id)),
    )
    return cur.fetchall()


def latest_measurement_day(cur, child_id, metric):
    cur.execute(
        """SELECT max(measured_on) AS last FROM growth.measurements
           WHERE child_id=%s AND metric=%s AND deleted_at IS NULL""",
        (str(child_id), metric),
    )
    return cur.fetchone()["last"]


def child_birth_date(cur, child_id):
    cur.execute("SELECT date_of_birth FROM child.children WHERE id=%s AND deleted_at IS NULL", (str(child_id),))
    row = cur.fetchone()
    return row["date_of_birth"] if row else None


def upsert_growth_setting(cur, entry: GrowthReminderSetting, *, changed):
    cur.execute(
        """INSERT INTO growth.reminder_settings AS current
           (child_id,user_id,metric,enabled,snoozed_until,mode,interval_days)
           VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(child_id,user_id,metric) DO UPDATE
           SET enabled=CASE WHEN %s THEN excluded.enabled ELSE current.enabled END,
               snoozed_until=CASE WHEN %s THEN excluded.snoozed_until ELSE current.snoozed_until END,
               mode=CASE WHEN %s THEN excluded.mode ELSE current.mode END,
               interval_days=CASE WHEN %s THEN excluded.interval_days ELSE current.interval_days END,
               updated_at=now()""",
        (str(entry.child_id), str(entry.user_id), entry.metric, entry.enabled,
         entry.snoozed_until, entry.mode, entry.interval_days,
         "enabled" in changed, "snoozed_until" in changed, "mode" in changed,
         "interval_days" in changed),
    )


def mark_read(cur, target: NotificationReadSelection):
    cur.execute(
        f"""UPDATE notification.notifications n SET read_at=coalesce(read_at,now())
            WHERE n.user_id=%s AND (%s OR n.id=ANY(%s::uuid[])) AND {ACCESS}""",
        (str(target.user_id), target.all, [str(notification_id) for notification_id in target.ids]),
    )


def unread_count(cur, user_id):
    cur.execute(f"""SELECT count(*) AS count FROM notification.notifications n
                    WHERE n.user_id=%s AND n.read_at IS NULL AND {ACCESS}""", (str(user_id),))
    return cur.fetchone()["count"]


def inbox_items(cur, user_id, offset, limit):
    cur.execute(
        f"""SELECT n.*,t.code AS kind FROM notification.notifications n
            LEFT JOIN notification.notification_types t ON t.id=n.type_id
            WHERE n.user_id=%s AND {ACCESS} ORDER BY n.created_at DESC,n.id DESC LIMIT %s OFFSET %s""",
        (str(user_id), limit, offset),
    )
    return cur.fetchall()


def register_device(cur, entry: DeviceToken):
    cur.execute(
        """INSERT INTO account.device_tokens(user_id,session_id,fcm_token,platform)
           VALUES (%s,%s,%s,%s) ON CONFLICT(fcm_token) DO UPDATE SET user_id=excluded.user_id,
           session_id=excluded.session_id,platform=excluded.platform,is_active=true,updated_at=now()""",
        (str(entry.user_id), str(entry.session_id), entry.fcm_token, entry.platform),
    )


def remove_device(cur, target: DeviceTokenForUser):
    cur.execute("UPDATE account.device_tokens SET is_active=false WHERE user_id=%s AND fcm_token=%s",
                (str(target.user_id), target.fcm_token))


def lock_delivery_batch(cur, key):
    cur.execute("SELECT pg_try_advisory_xact_lock(%s) AS locked", (key,))
    return cur.fetchone()["locked"]


def active_user_ids(cur):
    cur.execute("SELECT id FROM account.users WHERE status='active'")
    return [row["id"] for row in cur.fetchall()]


def enqueue_pushes(cur, target: PendingPushNotifications):
    cur.execute(
        f"""INSERT INTO {target.table}(notification_id,device_token_id)
            SELECT n.id,d.id FROM notification.notifications n
            JOIN account.device_tokens d ON d.user_id=n.user_id AND d.is_active
            JOIN account.user_sessions s ON s.id=d.session_id AND s.revoked_at IS NULL AND s.expires_at>now()
            LEFT JOIN notification.preferences p ON p.user_id=n.user_id
            WHERE n.event_key IS NOT NULL AND n.resolved_at IS NULL AND n.read_at IS NULL
              AND n.created_at>now()-%s AND coalesce(p.push_enabled,true)
              AND {ACCESS} ON CONFLICT DO NOTHING""",
        (target.max_age,),
    )


def lock_pending_pushes(cur):
    cur.execute(
        f"""SELECT o.*,n.title,n.body,n.target_type,n.target_id,n.data,
                   d.fcm_token,d.user_id AS device_user,n.user_id,
                   (d.is_active AND n.resolved_at IS NULL AND n.read_at IS NULL
                    AND coalesce(p.push_enabled,true) AND s.revoked_at IS NULL AND s.expires_at>now()
                    AND {ACCESS}) AS allowed
            FROM notification.push_outbox o JOIN notification.notifications n ON n.id=o.notification_id
            JOIN account.device_tokens d ON d.id=o.device_token_id
            LEFT JOIN account.user_sessions s ON s.id=d.session_id
            LEFT JOIN notification.preferences p ON p.user_id=n.user_id
            WHERE o.status='queued' AND o.next_attempt_at<=now()
            ORDER BY o.next_attempt_at LIMIT 100 FOR UPDATE OF o SKIP LOCKED"""
    )
    return cur.fetchall()


def deactivate_unregistered_device(cur, target: UnregisteredDevice):
    cur.execute("UPDATE account.device_tokens SET is_active=false WHERE id=%s", (str(target.id),))


def update_push_outcome(cur, entry: PushOutboxEntry):
    cur.execute(
        """UPDATE notification.push_outbox SET status=%s,attempts=%s,last_error=%s,next_attempt_at=%s
           WHERE notification_id=%s AND device_token_id=%s""",
        (entry.status, entry.attempts, entry.last_error, entry.next_attempt_at,
         str(entry.notification_id), str(entry.device_token_id)),
    )
