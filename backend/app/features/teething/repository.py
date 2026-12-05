"""PostgreSQL access for primary-teeth records."""

from .entities import ChildTooth, ChildToothVersion


def list_records(cur, child_id):
    cur.execute(
        """SELECT tooth_code, erupted_at AS erupted_on, version, note
           FROM health.child_teeth WHERE child_id = %s ORDER BY erupted_at, tooth_code""",
        (str(child_id),),
    )
    return cur.fetchall()


def reference_exists(cur, tooth_code):
    cur.execute("SELECT 1 FROM health.tooth_references WHERE code = %s", (tooth_code,))
    return cur.fetchone() is not None


def insert(cur, entry: ChildTooth):
    cur.execute(
        """INSERT INTO health.child_teeth (child_id, tooth_code, erupted_at, created_by, updated_by, note)
           VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (child_id, tooth_code) DO NOTHING
           RETURNING tooth_code, erupted_at AS erupted_on, id, version, note""",
        (str(entry.child_id), entry.tooth_code, entry.erupted_at,
         str(entry.created_by), str(entry.updated_by), entry.note),
    )
    return cur.fetchone()


def update(cur, entry: ChildTooth, *, note_provided: bool):
    cur.execute(
        """UPDATE health.child_teeth SET erupted_at = %s, updated_by = %s,
           updated_at = now(), version = gen_random_uuid(),
           note = CASE WHEN %s THEN %s ELSE note END
           WHERE child_id = %s AND tooth_code = %s AND version = %s
           RETURNING tooth_code, erupted_at AS erupted_on, id, version, note""",
        (entry.erupted_at, str(entry.updated_by), note_provided, entry.note,
         str(entry.child_id), entry.tooth_code, str(entry.version)),
    )
    return cur.fetchone()


def delete(cur, target: ChildToothVersion):
    cur.execute(
        """DELETE FROM health.child_teeth
           WHERE child_id = %s AND tooth_code = %s AND version = %s RETURNING id""",
        (str(target.child_id), target.tooth_code, str(target.version) if target.version else None),
    )
    return cur.fetchone()


def exists(cur, child_id, tooth_code):
    cur.execute(
        "SELECT 1 FROM health.child_teeth WHERE child_id = %s AND tooth_code = %s",
        (str(child_id), tooth_code),
    )
    return cur.fetchone() is not None
