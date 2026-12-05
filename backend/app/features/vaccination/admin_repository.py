"""Queries for administration of the vaccination catalog."""

from .entities import Vaccine, VaccineProduct, VaccineSchedule


_VACCINE_SELECT = """
    SELECT v.id, v.code, v.name, v.disease, v.is_mandatory, v.description, v.is_active,
           v.choice_group, v.choice_option, v.choice_label, v.choice_default, v.sort_order,
           (SELECT count(*) FROM health.vaccine_schedules s WHERE s.vaccine_id = v.id)::int
             AS schedule_count
    FROM health.vaccines v
"""

_PRODUCT_SELECT = """
    SELECT p.id, p.vaccine_id, v.name AS vaccine_name, p.code, p.name, p.origin, p.dose_count,
           p.note, p.is_active,
           (SELECT count(*) FROM health.child_vaccinations cv WHERE cv.product_id = p.id)::int
             AS record_count
    FROM health.vaccine_products p
    JOIN health.vaccines v ON v.id = p.vaccine_id
"""

_SCHEDULE_SELECT = """
    SELECT s.id, s.vaccine_id, v.name AS vaccine_name, s.code, s.dose_number, s.dose_label,
           s.age_weeks, s.age_months, s.offset_days, s.age_to_days,
           s.after_schedule_id, prev.code AS after_code, s.min_interval_days,
           s.repeat_every_months, s.repeat_until_months, s.is_mandatory,
           coalesce(s.is_mandatory, v.is_mandatory) AS is_tcmr, s.note, s.is_active,
           (SELECT count(*) FROM health.child_vaccinations cv WHERE cv.schedule_id = s.id)::int
             AS record_count
    FROM health.vaccine_schedules s
    JOIN health.vaccines v ON v.id = s.vaccine_id
    LEFT JOIN health.vaccine_schedules prev ON prev.id = s.after_schedule_id
"""


_CATALOG_QUERIES = {
    Vaccine: (_VACCINE_SELECT, "v", "v.is_active DESC, v.sort_order, v.name"),
    VaccineProduct: (_PRODUCT_SELECT, "p", "v.sort_order, p.id"),
    VaccineSchedule: (_SCHEDULE_SELECT, "s", "s.age_from_days, v.sort_order, s.dose_number"),
}


def get_entry(cur, entity_type, entry_id):
    query, alias, _ = _CATALOG_QUERIES[entity_type]
    cur.execute(f"{query} WHERE {alias}.id = %s", (entry_id,))
    return cur.fetchone()


def list_entries(cur, entity_type):
    query, _, ordering = _CATALOG_QUERIES[entity_type]
    cur.execute(f"{query} ORDER BY {ordering}")
    return cur.fetchall()


def insert(cur, entry: Vaccine | VaccineProduct | VaccineSchedule, columns):
    values = {name: getattr(entry, name) for name in columns}
    placeholders = ", ".join(f"%({key})s" for key in values)
    cur.execute(f"INSERT INTO {entry.table} ({', '.join(values)}) VALUES ({placeholders}) RETURNING id", values)
    return cur.fetchone()["id"]


def update(cur, entry: Vaccine | VaccineProduct | VaccineSchedule, columns):
    values = {name: getattr(entry, name) for name in columns}
    assignments = ", ".join(f"{name} = %({name})s" for name in values)
    cur.execute(f"UPDATE {entry.table} SET {assignments} WHERE id = %(_id)s", {**values, "_id": entry.id})


def delete_schedule(cur, entry: VaccineSchedule):
    cur.execute("DELETE FROM health.vaccine_schedules WHERE id = %s", (entry.id,))


def schedule_link(cur, schedule_id):
    cur.execute(
        "SELECT vaccine_id, after_schedule_id FROM health.vaccine_schedules WHERE id = %s",
        (schedule_id,),
    )
    return cur.fetchone()


def custom_dose_rows(cur):
    cur.execute(
        r"""
        WITH custom AS (
            SELECT lower(btrim(regexp_replace(cv.custom_name, '\s+', ' ', 'g'))) AS key,
                   btrim(regexp_replace(cv.custom_name, '\s+', ' ', 'g')) AS name,
                   nullif(btrim(cv.custom_disease), '') AS prevents,
                   cv.child_id, cv.status, cv.created_at
            FROM health.child_vaccinations cv
            JOIN child.children c ON c.id = cv.child_id AND c.deleted_at IS NULL
            WHERE cv.schedule_id IS NULL
        ),
        grouped AS (
            SELECT key,
                   mode() WITHIN GROUP (ORDER BY name) AS name,
                   mode() WITHIN GROUP (ORDER BY prevents) AS prevents,
                   count(DISTINCT child_id)::int AS child_count,
                   count(*)::int AS dose_count,
                   count(*) FILTER (WHERE status = 'done')::int AS given_count,
                   count(*) FILTER (WHERE status = 'planned')::int AS planned_count,
                   min(created_at) AS first_recorded_at,
                   max(created_at) AS last_recorded_at
            FROM custom GROUP BY key
        ),
        catalog AS (
            SELECT lower(name) AS key, code FROM health.vaccines
            UNION
            SELECT lower(p.name), v.code FROM health.vaccine_products p
            JOIN health.vaccines v ON v.id = p.vaccine_id
        )
        SELECT g.*, (SELECT min(code) FROM catalog k WHERE k.key = g.key) AS catalog_vaccine,
               (SELECT count(DISTINCT child_id) FROM custom)::int AS total_children
        FROM grouped g
        ORDER BY g.last_recorded_at DESC, g.key
        """,
    )
    return cur.fetchall()
