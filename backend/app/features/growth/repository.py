"""psycopg3 only; a parent row lock serializes all growth writers/publishers."""

from app.core.database import transaction
from .entities import (
    GrowthEvaluationsForChild,
    GrowthEvaluationsForMeasurements,
    GrowthMeasurement,
    GrowthMeasurementRemoval,
    GrowthRemindersForMetric,
)
from .errors import GrowthError


def child(db, child_id, user_id, *, edit=False, lock=False):
    row = db.execute(
        """SELECT c.*, CASE WHEN c.owner_user_id=%s THEN 'edit'
        ELSE coalesce(p.access_level,'none') END AS growth_access
        FROM child.children c
        LEFT JOIN child.child_members m ON m.child_id=c.id AND m.user_id=%s AND m.status='active'
        LEFT JOIN child.child_member_permissions p ON p.member_id=m.id AND p.data_scope='growth'
        WHERE c.id=%s AND c.deleted_at IS NULL"""
        + (" FOR UPDATE OF c" if lock else ""),
        (user_id, user_id, child_id),
    ).fetchone()
    if not row or row["growth_access"] == "none":
        raise GrowthError(404, "RESOURCE_NOT_FOUND")
    if edit and row["growth_access"] != "edit":
        raise GrowthError(403, "UNAUTHORIZED_CAREGIVER")
    return row


def snapshot(child_id, user_id):
    with transaction() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        profile = child(db, child_id, user_id, lock=True)
        measurements = db.execute(
            "SELECT * FROM growth.measurements WHERE child_id=%s AND deleted_at IS NULL ORDER BY measured_on,metric",
            (child_id,),
        ).fetchall()
        evaluations = db.execute(
            "SELECT * FROM growth.evaluations WHERE child_id=%s", (child_id,)
        ).fetchall()
        return profile, measurements, evaluations


def invalidate(db, target: GrowthEvaluationsForMeasurements):
    if target.measurement_ids:
        ids = list(target.measurement_ids)
        db.execute(
            f"DELETE FROM {target.table} WHERE measurement_id=ANY(%s::uuid[]) OR paired_measurement_id=ANY(%s::uuid[])",
            (ids, ids),
        )


def get_active_measurement(db, child_id, measurement_id):
    return db.execute(
        "SELECT * FROM growth.measurements WHERE id=%s AND child_id=%s AND deleted_at IS NULL",
        (measurement_id, child_id),
    ).fetchone()


def get_measurement_for_day(db, child_id, metric, day):
    return db.execute(
        """SELECT * FROM growth.measurements
           WHERE child_id=%s AND metric=%s AND measured_on=%s AND deleted_at IS NULL""",
        (child_id, metric, day),
    ).fetchone()


def measurements_for_day(db, child_id, day):
    return db.execute(
        """SELECT * FROM growth.measurements
           WHERE child_id=%s AND measured_on=%s AND deleted_at IS NULL ORDER BY metric""",
        (child_id, day),
    ).fetchall()


def latest_day(db, child_id, metric):
    return db.execute(
        """SELECT max(measured_on) AS latest FROM growth.measurements
           WHERE child_id=%s AND metric=%s AND deleted_at IS NULL""",
        (child_id, metric),
    ).fetchone()["latest"]


def upsert_for_day(db, entry: GrowthMeasurement):
    return db.execute(
        f"""INSERT INTO {entry.table}
            (child_id, metric, value, measure_position, measured_at, measured_on, note, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(child_id,metric,measured_on) WHERE deleted_at IS NULL
            DO UPDATE SET value=excluded.value, measure_position=excluded.measure_position,
                          measured_at=excluded.measured_at, note=excluded.note, updated_at=now()
            RETURNING id""",
        (entry.child_id, entry.metric, entry.value, entry.measure_position,
         entry.measured_at, entry.measured_on, entry.note, entry.created_by),
    ).fetchone()["id"]


def insert_measurement(db, entry: GrowthMeasurement):
    return db.execute(
        f"""INSERT INTO {entry.table}
            (child_id, metric, value, measured_on, measured_at, measure_position, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (entry.child_id, entry.metric, entry.value, entry.measured_on,
         entry.measured_at, entry.measure_position, entry.created_by),
    ).fetchone()


def update_measurement(db, entry: GrowthMeasurement):
    return db.execute(
        f"""UPDATE {entry.table} SET value=%s, measured_on=%s, measured_at=%s,
            measure_position=%s, updated_at=now() WHERE id=%s RETURNING *""",
        (entry.value, entry.measured_on, entry.measured_at, entry.measure_position, entry.id),
    ).fetchone()


def soft_delete_measurement(db, target: GrowthMeasurementRemoval) -> bool:
    return db.execute(
        f"""UPDATE {target.table} SET deleted_at=coalesce(deleted_at,now()), updated_at=now()
            WHERE id=%s AND child_id=%s RETURNING id""",
        (target.measurement_id, target.child_id),
    ).fetchone() is not None


def invalidate_for_child(db, target: GrowthEvaluationsForChild):
    db.execute(f"DELETE FROM {target.table} WHERE child_id=%s", (target.child_id,))


def clear_snooze(db, target: GrowthRemindersForMetric):
    db.execute(
        f"UPDATE {target.table} SET snoozed_until=NULL WHERE child_id=%s AND metric=%s",
        (target.child_id, target.metric),
    )


def insert_sample_measurement(db, entry: GrowthMeasurement) -> int:
    return db.execute(
        """INSERT INTO growth.measurements
           (id,child_id,metric,value,measure_position,measured_at,measured_on,note)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (entry.id, entry.child_id, entry.metric, entry.value, entry.measure_position,
         entry.measured_at, entry.measured_on, entry.note),
    ).rowcount
