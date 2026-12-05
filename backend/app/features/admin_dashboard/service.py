"""Dashboard admin: đếm trực tiếp trên các bảng nghiệp vụ, không lưu bảng tổng hợp."""

import datetime as dt

from psycopg2.extensions import connection as Connection

from . import repository

BUCKETS = 10  # số cột của biểu đồ nhỏ trên mỗi thẻ
LOCAL_TZ = dt.timezone(dt.timedelta(hours=7))  # from/to là ngày theo giờ Việt Nam (không có DST)




def _window(repo, cur, date_from: dt.date | None, date_to: dt.date | None):
    """[start, end); không chọn ngày bắt đầu thì lấy từ người dùng đầu tiên."""
    now = dt.datetime.now(LOCAL_TZ)
    end = (
        dt.datetime.combine(date_to + dt.timedelta(days=1), dt.time(), LOCAL_TZ)
        if date_to
        else now
    )
    if date_from:
        start = dt.datetime.combine(date_from, dt.time(), LOCAL_TZ)
    else:
        start = repo.first_user_created_at(cur) or end - dt.timedelta(days=30)
    if start >= end:
        start = end - dt.timedelta(days=1)
    return start, end


def _series(repo, cur, name: str, start: dt.datetime, end: dt.datetime) -> list[int]:
    counts = [0] * BUCKETS
    for row in repo.series_buckets(cur, name, start, end, BUCKETS):
        if 1 <= row["bucket"] <= BUCKETS:
            counts[row["bucket"] - 1] = row["total"]
    return counts


def dashboard(conn: Connection, date_from: dt.date | None, date_to: dt.date | None, *, repo=repository) -> dict:
    with conn.cursor() as cur:
        start, end = _window(repo, cur, date_from, date_to)
        window = {"start": start, "end": end, "since30": dt.datetime.now(LOCAL_TZ) - dt.timedelta(days=30)}
        totals = repo.totals(cur, window)
        series = {name: _series(repo, cur, name, start, end) for name in repo.SERIES_NAMES}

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
        deletions = cur.fetchall()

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
        newest = cur.fetchall()

    started = totals["assessments_started"]
    return {
        "range": {"start": start, "end": end},
        "users": {
            "total": totals["users_total"],
            "active": totals["users_active"],
            "new30d": totals["users_new30"],
            "newInRange": sum(series["users"]),
            "series": series["users"],
        },
        "children": {
            "total": totals["children_total"],
            "new30d": totals["children_new30"],
            "newInRange": sum(series["children"]),
            "series": series["children"],
        },
        "assessments": {
            "completedInRange": sum(series["assessments"]),
            "completionRate": round(100 * totals["assessments_started_completed"] / started) if started else None,
            "series": series["assessments"],
        },
        "diary": {
            "entriesInRange": sum(series["diary"]),
            "childrenInRange": totals["diary_children"],
            "series": series["diary"],
        },
        "pendingDeletions": [
            {
                "id": row["id"],
                "userId": row["user_id"],
                "name": row["display_name"],
                "contact": row["email"] or row["phone"],
                "reason": row["reason"],
                "requestedAt": row["requested_at"],
                "scheduledAt": row["scheduled_at"],
                "ownedChildren": row["owned_children"],
            }
            for row in deletions
        ],
        "newestUsers": [
            {
                "id": row["id"],
                "name": row["display_name"],
                "email": row["email"],
                "phone": row["phone"],
                "status": row["status"],
                "joinedAt": row["created_at"],
                "ownedChildren": row["owned_children"],
            }
            for row in newest
        ],
    }
