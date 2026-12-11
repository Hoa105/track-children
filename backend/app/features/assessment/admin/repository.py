"""Persistence operations for assessment content administration."""

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from psycopg2.extras import Json

from ..entities import ContentItem, ContentReview, ContentRevision, QuestionSet


@dataclass(frozen=True, slots=True)
class ContentItemsForSet:
    table: ClassVar[str] = ContentItem.table

    question_set_id: UUID


@dataclass(frozen=True, slots=True)
class ContentItemIds:
    table: ClassVar[str] = ContentItem.table

    ids: tuple[UUID, ...]


def insert_question_set(cur, entry: QuestionSet, *, ignore_existing=False):
    sql = """INSERT INTO assessment.question_sets
             (code, age_months, version, locale, source_name, created_by)
             VALUES (%s,%s,%s,%s,%s,%s)"""
    if ignore_existing:
        sql += " ON CONFLICT (code) DO NOTHING"
    cur.execute(
        sql + " RETURNING *",
        (entry.code, entry.age_months, entry.version, entry.locale, entry.source_name, entry.created_by),
    )
    return cur.fetchone()


def update_set_source(cur, entry: QuestionSet):
    cur.execute(
        "UPDATE assessment.question_sets SET source_name=%s,updated_at=now() WHERE id=%s",
        (entry.source_name, entry.id),
    )


def insert_content(cur, entry: ContentItem):
    cur.execute(
        """INSERT INTO assessment.content_items
           (kind, stable_code, question_set_id, source_domain, app_domain, order_index, created_by, updated_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (entry.kind, entry.stable_code, entry.question_set_id, entry.source_domain,
         entry.app_domain, entry.order_index, entry.created_by, entry.updated_by),
    )
    return cur.fetchone()["id"]


def insert_revision(cur, entry: ContentRevision):
    cur.execute(
        """INSERT INTO assessment.content_revisions
           (content_item_id, revision, locale, payload, source_refs, created_by)
           VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s)""",
        (entry.content_item_id, entry.revision, entry.locale, Json(entry.payload),
         Json(entry.source_refs), entry.created_by),
    )


def advance_revision(cur, entry: ContentItem):
    cur.execute(
        """UPDATE assessment.content_items SET current_revision=%s,updated_by=%s,updated_at=now(),
           app_domain=COALESCE(%s,app_domain),source_domain=COALESCE(%s,source_domain) WHERE id=%s""",
        (entry.current_revision, entry.updated_by, entry.app_domain, entry.source_domain, entry.id),
    )


def insert_review(cur, entry: ContentReview):
    cur.execute(
        """INSERT INTO assessment.content_reviews
           (content_item_id, revision, review_type, decision, reviewer_id, evidence_ref, note)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (entry.content_item_id, entry.revision, entry.review_type, entry.decision,
         entry.reviewer_id, entry.evidence_ref, entry.note),
    )


def publish_item(cur, entry: ContentItem):
    cur.execute(
        """UPDATE assessment.content_items SET published_revision=%s,is_active=%s,updated_at=now()
           WHERE id=%s""",
        (entry.published_revision, entry.is_active, entry.id),
    )


def publish_items_for_set(cur, target: ContentItemsForSet):
    cur.execute(
        """UPDATE assessment.content_items SET published_revision=current_revision,updated_at=now()
           WHERE question_set_id=%s AND deleted_at IS NULL""",
        (target.question_set_id,),
    )


def publish_set(cur, entry: QuestionSet):
    cur.execute(
        "UPDATE assessment.question_sets SET status=%s,is_active=%s,updated_at=now() WHERE id=%s",
        (entry.status, entry.is_active, entry.id),
    )


def set_availability(cur, entry: ContentItem | QuestionSet):
    cur.execute(f"UPDATE {entry.table} SET is_active=%s,updated_at=now() WHERE id=%s",
                (entry.is_active, entry.id))


def soft_delete(cur, entry: ContentItem | QuestionSet):
    cur.execute(
        f"""UPDATE {entry.table} SET is_active=false,deleted_at=COALESCE(deleted_at,now()),
            updated_at=now() WHERE id=%s""",
        (entry.id,),
    )


def restore(cur, entry: ContentItem | QuestionSet):
    cur.execute(
        f"UPDATE {entry.table} SET is_active=false,deleted_at=NULL,updated_at=now() WHERE id=%s",
        (entry.id,),
    )


def move_content(cur, entry: ContentItem, *, touch=True):
    sql = "UPDATE assessment.content_items SET order_index=%s"
    if touch:
        sql += ",updated_at=now()"
    cur.execute(sql + " WHERE id=%s", (entry.order_index, entry.id))


def move_order_out_of_way(cur, target: ContentItemsForSet):
    cur.execute(
        """UPDATE assessment.content_items SET order_index=-order_index-10000
           WHERE question_set_id=%s AND deleted_at IS NULL""",
        (target.question_set_id,),
    )


def show_items(cur, target: ContentItemIds):
    cur.execute(
        "UPDATE assessment.content_items SET is_active=true,updated_at=now() WHERE id=ANY(%s)",
        (list(target.ids),),
    )

SET_SELECT = '''SELECT qs.id,qs.code,qs.age_months,qs.version,qs.locale,qs.source_name,
 qs.status,qs.is_active,qs.deleted_at,qs.created_by,qs.created_at,
 GREATEST(qs.updated_at,(SELECT MAX(changed.updated_at) FROM assessment.content_items changed
 WHERE changed.question_set_id=qs.id)) AS updated_at,
 count(ci.id)::int AS content_count,
 count(ci.id) FILTER (WHERE ci.published_revision IS NOT NULL)::int AS published_count,
 count(ci.id) FILTER (WHERE ci.published_revision IS NOT NULL AND ci.is_active)::int AS visible_question_count
 FROM assessment.question_sets qs LEFT JOIN assessment.content_items ci
 ON ci.question_set_id=qs.id AND ci.deleted_at IS NULL'''

CONTENT_SELECT = '''SELECT ci.*, cr.payload, cr.source_refs, d.name AS domain_label,
 cr.created_at AS revision_created_at FROM assessment.content_items ci
 JOIN assessment.content_revisions cr ON cr.content_item_id=ci.id AND cr.revision=ci.current_revision
 LEFT JOIN criteria.developmental_domains d ON d.assessment_code=ci.app_domain'''


def list_sets(cur, status_filter):
    where = " WHERE qs.status=%s" if status_filter else ""
    cur.execute(SET_SELECT + where + " GROUP BY qs.id ORDER BY qs.age_months,qs.version DESC",
                (status_filter,) if status_filter else ())
    return cur.fetchall()


def get_set_summary(cur, set_id):
    cur.execute(SET_SELECT + " WHERE qs.id=%s GROUP BY qs.id", (set_id,))
    return cur.fetchone()


def get_set(cur, set_id, *, lock=False):
    sql = "SELECT * FROM assessment.question_sets WHERE id=%s"
    cur.execute(sql + (" FOR UPDATE" if lock else ""), (set_id,))
    return cur.fetchone()


def list_content(cur, question_set_id, kind, active_only):
    clauses = ["ci.kind='skill'"]
    params = []
    if question_set_id:
        clauses.append("ci.question_set_id=%s")
        params.append(question_set_id)
    if kind:
        clauses.append("ci.kind=%s")
        params.append(kind)
    if active_only:
        clauses.append("ci.is_active AND ci.deleted_at IS NULL")
    where = " WHERE " + " AND ".join(clauses)
    cur.execute(CONTENT_SELECT + where + " ORDER BY ci.order_index NULLS LAST,ci.stable_code", params)
    return cur.fetchall()


def get_content(cur, item_id):
    cur.execute(CONTENT_SELECT + " WHERE ci.id=%s", (item_id,))
    return cur.fetchone()


def get_item(cur, item_id, *, lock=False):
    sql = "SELECT * FROM assessment.content_items WHERE id=%s"
    cur.execute(sql + (" FOR UPDATE" if lock else ""), (item_id,))
    return cur.fetchone()


def get_revision(cur, item_id, revision):
    cur.execute(
        "SELECT payload,source_refs,locale FROM assessment.content_revisions WHERE content_item_id=%s AND revision=%s",
        (item_id, revision),
    )
    return cur.fetchone()


def list_revisions(cur, item_id):
    cur.execute("SELECT * FROM assessment.content_revisions WHERE content_item_id=%s ORDER BY revision DESC",
                (item_id,))
    return cur.fetchall()


def latest_reviews(cur, item_id, revision):
    cur.execute(
        """SELECT DISTINCT ON (review_type) review_type,decision,note,evidence_ref,reviewed_at,reviewer_id
           FROM assessment.content_reviews WHERE content_item_id=%s AND revision=%s
           ORDER BY review_type,reviewed_at DESC,id DESC""",
        (item_id, revision),
    )
    return {row["review_type"]: dict(row) for row in cur.fetchall()}


def items_for_set(cur, set_id, *, active_only=False, lock=False):
    sql = "SELECT * FROM assessment.content_items WHERE question_set_id=%s AND deleted_at IS NULL"
    if active_only:
        sql += " AND is_active"
    if lock:
        sql += " ORDER BY id FOR UPDATE"
    cur.execute(sql, (set_id,))
    return cur.fetchall()


def unpublished_ids_for_release(cur, set_id):
    cur.execute(
        """SELECT id FROM assessment.content_items WHERE question_set_id=%s
           AND deleted_at IS NULL AND published_revision IS NULL ORDER BY id FOR UPDATE""", (set_id,),
    )
    return [row["id"] for row in cur.fetchall()]


def visible_item_count(cur, set_id):
    cur.execute(
        """SELECT count(*) AS count FROM assessment.content_items WHERE question_set_id=%s
           AND deleted_at IS NULL AND is_active AND published_revision IS NOT NULL""", (set_id,),
    )
    return cur.fetchone()["count"]


def item_at_position(cur, set_id, order_index, *, excluding=None):
    sql = "SELECT 1 FROM assessment.content_items WHERE question_set_id=%s AND order_index=%s AND deleted_at IS NULL"
    params = (set_id, order_index)
    if excluding is not None:
        sql += " AND stable_code<>%s"
        params += (excluding,)
    cur.execute(sql, params)
    return cur.fetchone() is not None


def next_position(cur, set_id):
    cur.execute(
        """SELECT COALESCE(MAX(order_index),0)+1 AS next FROM assessment.content_items
           WHERE question_set_id=%s AND deleted_at IS NULL""", (set_id,),
    )
    return cur.fetchone()["next"]


def audit_rows(cur, item_id):
    cur.execute(
        '''SELECT a.id,a.action,a.created_at,a.before_data,
         CASE WHEN ci.question_set_id=%s THEN COALESCE(a.after_data,'{}'::jsonb)||jsonb_build_object('code',ci.stable_code)
         ELSE a.after_data END AS after_data,u.full_name AS actor
         FROM admin.admin_audit_logs a LEFT JOIN admin.admin_users u ON u.id=a.admin_user_id
         LEFT JOIN assessment.content_items ci ON ci.id::text=a.entity_id AND a.entity_type IN ('assessment.content_item','development.content_item')
         WHERE (a.entity_id=%s OR ci.question_set_id=%s) AND (a.entity_type LIKE 'assessment.%%' OR a.entity_type LIKE 'development.%%')
         ORDER BY a.created_at DESC,a.id DESC LIMIT 100''',
        (item_id, str(item_id), item_id),
    )
    return cur.fetchall()


def content_by_code(cur, kind, code):
    cur.execute(CONTENT_SELECT + " WHERE ci.kind=%s AND ci.stable_code=%s", (kind, code))
    return cur.fetchone()


def set_by_code(cur, code):
    cur.execute("SELECT * FROM assessment.question_sets WHERE code=%s", (code,))
    return cur.fetchone()


def set_by_version(cur, age_months, version, locale):
    cur.execute("SELECT code FROM assessment.question_sets WHERE age_months=%s AND version=%s AND locale=%s",
                (age_months, version, locale))
    return cur.fetchone()


def fingerprint_rows(cur):
    cur.execute(
        """SELECT id,current_revision,published_revision,is_active,deleted_at,updated_at
           FROM assessment.content_items ORDER BY id"""
    )
    items = cur.fetchall()
    cur.execute("SELECT id,code,updated_at FROM assessment.question_sets ORDER BY id")
    return items, cur.fetchall()


def lock_catalog_for_import(cur):
    cur.execute("LOCK TABLE assessment.question_sets,assessment.content_items IN EXCLUSIVE MODE")
