"""PostgreSQL access for the mobile vaccination schedule, record and plans."""

from .entities import ChildVaccination, ChildVaccinePlan, VaccinationForChild, VaccinePlanForChild


_RECORD_SELECT = """
    SELECT cv.id AS row_id,
           coalesce(s.code || CASE WHEN cv.occurrence > 0 THEN '@' || cv.occurrence ELSE '' END,
                    cv.client_ref) AS id,
           cv.schedule_id IS NULL AS custom,
           cv.group_ref AS group_id,
           coalesce(v.name, cv.custom_name) AS name,
           coalesce(v.disease, cv.custom_disease, '') AS prevents,
           coalesce(s.dose_label, cv.dose_label, 'Mũi tiêm') AS dose_label,
           pr.code AS product,
           cv.status = 'done' AS given,
           coalesce(cv.vaccinated_at, cv.scheduled_date) AS date,
           cv.scheduled_date,
           coalesce(CASE WHEN cv.status = 'done' THEN cv.place ELSE cv.appointment_place END, '') AS place,
           cv.appointment_place,
           coalesce(cv.reaction_note, '') AS reaction,
           coalesce(cv.note, '') AS note
    FROM health.child_vaccinations cv
    LEFT JOIN health.vaccine_schedules s ON s.id = cv.schedule_id
    LEFT JOIN health.vaccines v ON v.id = s.vaccine_id
    LEFT JOIN health.vaccine_products pr ON pr.id = cv.product_id
"""


def get_schedule(cur):
    cur.execute(
        """
        SELECT v.code, v.name, coalesce(v.disease, '') AS prevents, v.is_mandatory AS is_tcmr,
               v.description, v.choice_group, v.choice_option, v.choice_label, v.choice_default,
               coalesce(json_agg(json_build_object(
                   'code', p.code, 'name', p.name, 'origin', p.origin, 'doseCount', p.dose_count)
                   ORDER BY p.id) FILTER (WHERE p.id IS NOT NULL), '[]') AS products
        FROM health.vaccines v
        LEFT JOIN health.vaccine_products p ON p.vaccine_id = v.id AND p.is_active
        WHERE v.is_active
        GROUP BY v.id
        ORDER BY v.sort_order, v.id
        """,
    )
    vaccines = cur.fetchall()
    cur.execute(
        """
        SELECT s.code AS id, v.code AS vaccine, s.dose_number,
               coalesce(s.dose_label, 'Mũi ' || s.dose_number) AS dose_label,
               s.age_weeks, s.age_months, s.offset_days, prev.code AS after_dose,
               s.min_interval_days, s.repeat_every_months, s.repeat_until_months,
               coalesce(s.is_mandatory, v.is_mandatory) AS is_tcmr, s.note
        FROM health.vaccine_schedules s
        JOIN health.vaccines v ON v.id = s.vaccine_id
        LEFT JOIN health.vaccine_schedules prev ON prev.id = s.after_schedule_id
        WHERE s.is_active AND v.is_active AND s.code IS NOT NULL
        ORDER BY s.age_from_days, v.sort_order, s.dose_number
        """,
    )
    return {"vaccines": vaccines, "doses": cur.fetchall()}


def list_records(cur, child_id):
    cur.execute(
        _RECORD_SELECT
        + " WHERE cv.child_id = %s AND (cv.status <> 'skipped')"
        + " ORDER BY coalesce(cv.vaccinated_at, cv.scheduled_date), cv.created_at",
        (str(child_id),),
    )
    return cur.fetchall()


def find_schedules(cur, codes):
    cur.execute(
        """
        SELECT code, id, vaccine_id, repeat_every_months FROM health.vaccine_schedules
        WHERE code = ANY(%s)
        """,
        (list(codes),),
    )
    return {row["code"]: row for row in cur.fetchall()}


def find_products(cur, codes):
    cur.execute(
        "SELECT code, id, vaccine_id FROM health.vaccine_products WHERE code = ANY(%s)",
        (codes,),
    )
    return {row["code"]: row for row in cur.fetchall()}


def _record_parameters(entry: ChildVaccination):
    return {
        "child": str(entry.child_id),
        "user": str(entry.created_by),
        "product": entry.product_id,
        "status": entry.status,
        "vaccinated_at": entry.vaccinated_at,
        "scheduled_date": entry.scheduled_date,
        "place": entry.place,
        "appointment_place": entry.appointment_place,
        "keep_appointment": entry.keep_appointment,
        "reaction": entry.reaction_note,
        "note": entry.note,
    }


def upsert_custom_record(cur, entry: ChildVaccination):
    cur.execute(
        """
        INSERT INTO health.child_vaccinations
          (child_id, client_ref, group_ref, custom_name, custom_disease, dose_label,
           product_id, status, vaccinated_at, scheduled_date, place, appointment_place,
           reaction_note, note, created_by, updated_by)
        VALUES (%(child)s, %(ref)s, %(group)s, %(name)s, %(prevents)s, %(dose)s,
           %(product)s, %(status)s, %(vaccinated_at)s, %(scheduled_date)s, %(place)s,
           %(appointment_place)s, %(reaction)s, %(note)s, %(user)s, %(user)s)
        ON CONFLICT (child_id, client_ref) WHERE client_ref IS NOT NULL DO UPDATE SET
          group_ref = EXCLUDED.group_ref, custom_name = EXCLUDED.custom_name,
          custom_disease = EXCLUDED.custom_disease, dose_label = EXCLUDED.dose_label,
          product_id = EXCLUDED.product_id,
          status = EXCLUDED.status, vaccinated_at = EXCLUDED.vaccinated_at,
          scheduled_date = CASE WHEN %(keep_appointment)s
              THEN coalesce(EXCLUDED.scheduled_date, child_vaccinations.scheduled_date)
              ELSE EXCLUDED.scheduled_date END,
          place = EXCLUDED.place,
          appointment_place = CASE WHEN %(keep_appointment)s
              THEN coalesce(EXCLUDED.appointment_place, child_vaccinations.appointment_place)
              ELSE EXCLUDED.appointment_place END,
          reaction_note = EXCLUDED.reaction_note, note = EXCLUDED.note,
          updated_by = EXCLUDED.updated_by
        RETURNING id, (xmax = 0) AS inserted
        """,
        {
            **_record_parameters(entry),
            "ref": entry.client_ref,
            "group": entry.group_ref,
            "name": entry.custom_name,
            "prevents": entry.custom_disease,
            "dose": entry.dose_label,
        },
    )
    return cur.fetchone()


def upsert_scheduled_record(cur, entry: ChildVaccination):
    cur.execute(
        """
        INSERT INTO health.child_vaccinations
          (child_id, schedule_id, occurrence, product_id, status, vaccinated_at,
           scheduled_date, place, appointment_place, reaction_note, note,
           created_by, updated_by)
        VALUES (%(child)s, %(schedule)s, %(occurrence)s, %(product)s, %(status)s,
           %(vaccinated_at)s, %(scheduled_date)s, %(place)s, %(appointment_place)s,
           %(reaction)s, %(note)s, %(user)s, %(user)s)
        ON CONFLICT (child_id, schedule_id, occurrence) DO UPDATE SET
          product_id = EXCLUDED.product_id,
          status = EXCLUDED.status, vaccinated_at = EXCLUDED.vaccinated_at,
          scheduled_date = CASE WHEN %(keep_appointment)s
              THEN coalesce(EXCLUDED.scheduled_date, child_vaccinations.scheduled_date)
              ELSE EXCLUDED.scheduled_date END,
          place = EXCLUDED.place,
          appointment_place = CASE WHEN %(keep_appointment)s
              THEN coalesce(EXCLUDED.appointment_place, child_vaccinations.appointment_place)
              ELSE EXCLUDED.appointment_place END,
          reaction_note = EXCLUDED.reaction_note, note = EXCLUDED.note,
          updated_by = EXCLUDED.updated_by
        RETURNING id, (xmax = 0) AS inserted
        """,
        {**_record_parameters(entry), "schedule": entry.schedule_id, "occurrence": entry.occurrence},
    )
    return cur.fetchone()


def records_by_id(cur, ids):
    cur.execute(_RECORD_SELECT + " WHERE cv.id = ANY(%s::uuid[])", ([str(record_id) for record_id in ids],))
    return cur.fetchall()


def delete_record(cur, target: VaccinationForChild):
    cur.execute(
        """
        DELETE FROM health.child_vaccinations
        WHERE child_id = %(child)s
          AND (client_ref = %(ref)s
               OR (occurrence = %(occurrence)s AND schedule_id =
                   (SELECT id FROM health.vaccine_schedules WHERE code = %(code)s)))
        RETURNING id
        """,
        {
            "child": str(target.child_id),
            "ref": target.client_ref,
            "code": target.schedule_code,
            "occurrence": target.occurrence,
        },
    )
    return cur.fetchall()


def list_plans(cur, child_id):
    cur.execute(
        """
        SELECT v.code, p.included FROM health.child_vaccine_plans p
        JOIN health.vaccines v ON v.id = p.vaccine_id
        WHERE p.child_id = %s
        """,
        (str(child_id),),
    )
    return {row["code"]: row["included"] for row in cur.fetchall()}


def vaccine_ids(cur, codes):
    cur.execute("SELECT code, id FROM health.vaccines WHERE code = ANY(%s)", (list(codes),))
    return {row["code"]: row["id"] for row in cur.fetchall()}


def delete_plan(cur, target: VaccinePlanForChild):
    cur.execute("DELETE FROM health.child_vaccine_plans WHERE child_id = %s AND vaccine_id = %s", (str(target.child_id), target.vaccine_id))


def upsert_plan(cur, entry: ChildVaccinePlan):
    cur.execute(
        """
        INSERT INTO health.child_vaccine_plans (child_id, vaccine_id, included, updated_by)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (child_id, vaccine_id) DO UPDATE
          SET included = EXCLUDED.included, updated_by = EXCLUDED.updated_by
        """,
        (str(entry.child_id), entry.vaccine_id, entry.included, str(entry.updated_by)),
    )
