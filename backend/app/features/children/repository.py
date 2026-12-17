"""PostgreSQL reads and writes for child profiles."""

from dataclasses import fields
from uuid import UUID

from app.features.sharing.entities import ChildInvitation, ChildMember
from app.features.notifications.entities import Notification

from .entities import ChildProfile, OwnershipTransfer


def list_for_user(db, user_id: UUID):
    return db.execute(
        """
        SELECT c.*, c.owner_user_id=%s AS is_owner, m.relationship AS member_relationship,
               coalesce(jsonb_object_agg(p.data_scope, p.access_level)
                 FILTER (WHERE p.data_scope IS NOT NULL), '{}'::jsonb) AS permissions
        FROM child.children c
        LEFT JOIN child.child_members m ON m.child_id=c.id AND m.user_id=%s AND m.status='active'
        LEFT JOIN child.child_member_permissions p ON p.member_id=m.id
        WHERE c.deleted_at IS NULL AND (c.owner_user_id=%s OR m.id IS NOT NULL)
        GROUP BY c.id, m.id
        ORDER BY c.date_of_birth DESC,c.id
        """,
        (user_id, user_id, user_id),
    ).fetchall()


def lock_profile(db, child_id: UUID) -> ChildProfile | None:
    row = db.execute(
        "SELECT * FROM child.children WHERE id=%s AND deleted_at IS NULL FOR UPDATE",
        (child_id,),
    ).fetchone()
    if row is None:
        return None
    return ChildProfile(**{field.name: row[field.name] for field in fields(ChildProfile)})


def insert_profile(db, profile: ChildProfile):
    return db.execute(
        """INSERT INTO child.children
               (id, owner_user_id, full_name, date_of_birth, gender, gestational_weeks, birth_weight_kg)
           SELECT %s, %s, %s, %s, %s, %s, %s
           WHERE NOT EXISTS (SELECT FROM child.ai_cleanup WHERE child_id = %s)
           ON CONFLICT (id) DO NOTHING
           RETURNING *""",
        (profile.id, profile.owner_user_id, profile.full_name, profile.date_of_birth,
         profile.gender, profile.gestational_weeks, profile.birth_weight_kg, profile.id),
    ).fetchone()


def update_profile(db, profile: ChildProfile):
    return db.execute(
        """UPDATE child.children
           SET full_name=%s, date_of_birth=%s, gender=%s, gestational_weeks=%s,
               birth_weight_kg=%s, updated_at=now()
           WHERE id=%s
           RETURNING *""",
        (profile.full_name, profile.date_of_birth, profile.gender,
         profile.gestational_weeks, profile.birth_weight_kg, profile.id),
    ).fetchone()


def soft_delete(db, profile: ChildProfile) -> None:
    db.execute(
        f"UPDATE {ChildProfile.table} SET deleted_at=now(), updated_at=now(), avatar_url=NULL WHERE id=%s",
        (profile.id,),
    )
    db.execute(
        "INSERT INTO child.ai_cleanup (child_id) VALUES (%s) ON CONFLICT DO NOTHING",
        (profile.id,),
    )
    db.execute(
        "INSERT INTO child.media_cleanup (child_id) VALUES (%s) ON CONFLICT DO NOTHING",
        (profile.id,),
    )
    db.execute(
        f"UPDATE {ChildInvitation.table} SET status='cancelled', responded_at=now() WHERE child_id=%s AND status='pending'",
        (profile.id,),
    )
    db.execute(
        f"UPDATE {OwnershipTransfer.table} SET status='cancelled', responded_at=now() WHERE child_id=%s AND status='pending'",
        (profile.id,),
    )
    db.execute(
        f"DELETE FROM {ChildMember.table} WHERE child_id=%s",
        (profile.id,),
    )
    db.execute(
        f"DELETE FROM {Notification.table} WHERE child_id=%s",
        (profile.id,),
    )


def upsert_local_profile(cur, profile: ChildProfile) -> bool:
    cur.execute(
        """INSERT INTO child.children (id, owner_user_id, full_name, date_of_birth, gender)
           SELECT %s, %s, %s, %s, %s
           WHERE NOT EXISTS (SELECT FROM child.ai_cleanup WHERE child_id = %s)
           ON CONFLICT (id) DO UPDATE SET full_name = EXCLUDED.full_name,
               date_of_birth = EXCLUDED.date_of_birth, gender = EXCLUDED.gender
           WHERE child.children.owner_user_id = EXCLUDED.owner_user_id AND child.children.deleted_at IS NULL
           RETURNING id""",
        (str(profile.id), str(profile.owner_user_id), profile.full_name,
         profile.date_of_birth, profile.gender, str(profile.id)),
    )
    return cur.fetchone() is not None


def insert_sample_profile(executor, profile: ChildProfile):
    executor.execute(
        """INSERT INTO child.children
           (id,owner_user_id,full_name,nickname,date_of_birth,gender,
            gestational_weeks,birth_weight_kg,birth_height_cm,note)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
        (str(profile.id), str(profile.owner_user_id), profile.full_name, profile.nickname,
         profile.date_of_birth, profile.gender, profile.gestational_weeks,
         profile.birth_weight_kg, profile.birth_height_cm, profile.note),
    )


def sample_profile_identity(db, child_id: UUID):
    return db.execute(
        "SELECT owner_user_id,date_of_birth FROM child.children WHERE id=%s", (child_id,),
    ).fetchone()


def lock_active_birth_date(db, child_id: UUID):
    row = db.execute(
        """SELECT date_of_birth FROM child.children
           WHERE id=%s AND deleted_at IS NULL FOR SHARE""", (child_id,),
    ).fetchone()
    return row["date_of_birth"] if row else None
