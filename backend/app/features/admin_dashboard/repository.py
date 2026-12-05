"""PostgreSQL read projections for dashboard reports."""

_SERIES = {
    "users": ("account.users", "created_at", "status <> 'deleted'"),
    "children": ("child.children", "created_at", "deleted_at IS NULL"),
    "assessments": ("assessment.assessments", "completed_at", "status = 'completed'"),
    "diary": ("diary.diary_entries", "created_at", "deleted_at IS NULL"),
}

SERIES_NAMES = tuple(_SERIES)


def first_user_created_at(cur):
    cur.execute("SELECT min(created_at) AS first FROM account.users")
    return cur.fetchone()["first"]


def series_buckets(cur, name, start, end, buckets):
    table, column, condition = _SERIES[name]
    cur.execute(
        f"""
        SELECT width_bucket(extract(epoch FROM {column}), %(s)s, %(e)s, %(n)s) AS bucket,
               count(*)::int AS total
        FROM {table}
        WHERE {condition} AND {column} >= %(start)s AND {column} < %(end)s
        GROUP BY bucket
        """,
        {"s": start.timestamp(), "e": end.timestamp(), "n": buckets, "start": start, "end": end},
    )
    return cur.fetchall()


def totals(cur, window):
    cur.execute(
        """
        SELECT
          (SELECT count(*) FROM account.users WHERE status <> 'deleted')::int AS users_total,
          (SELECT count(*) FROM account.users WHERE status = 'active')::int AS users_active,
          (SELECT count(*) FROM account.users WHERE status <> 'deleted'
             AND created_at >= %(since30)s)::int AS users_new30,
          (SELECT count(*) FROM child.children WHERE deleted_at IS NULL)::int AS children_total,
          (SELECT count(*) FROM child.children WHERE deleted_at IS NULL
             AND created_at >= %(since30)s)::int AS children_new30,
          (SELECT count(*) FROM assessment.assessments
             WHERE started_at >= %(start)s AND started_at < %(end)s)::int AS assessments_started,
          (SELECT count(*) FROM assessment.assessments WHERE status = 'completed'
             AND started_at >= %(start)s AND started_at < %(end)s)::int AS assessments_started_completed,
          (SELECT count(DISTINCT child_id) FROM diary.diary_entries WHERE deleted_at IS NULL
             AND created_at >= %(start)s AND created_at < %(end)s)::int AS diary_children
        """,
        window,
    )
    return cur.fetchone()


def pending_deletions(cur, window):
    cur.execute(
        """
        SELECT r.id, r.user_id, u.display_name, u.email, u.phone, r.reason,
               r.requested_at, r.scheduled_at,
               (SELECT count(*) FROM child.children c
                WHERE c.owner_user_id = r.user_id AND c.deleted_at IS NULL)::int AS owned_children
        FROM account.data_deletion_requests r
        JOIN account.users u ON u.id = r.user_id
        WHERE r.status = 'pending' AND r.requested_at >= %(start)s AND r.requested_at < %(end)s
        ORDER BY r.scheduled_at NULLS LAST, r.requested_at
        """,
        window,
    )
    return cur.fetchall()


def newest_users(cur, window):
    cur.execute(
        """
        SELECT u.id, u.display_name, u.email, u.phone, u.status, u.created_at,
               (SELECT count(*) FROM child.children c
                WHERE c.owner_user_id = u.id AND c.deleted_at IS NULL)::int AS owned_children
        FROM account.users u
        WHERE u.status <> 'deleted' AND u.created_at >= %(start)s AND u.created_at < %(end)s
        ORDER BY u.created_at DESC
        LIMIT 5
        """,
        window,
    )
    return cur.fetchall()
