"""SQL for the mobile milestone assessment workflow."""

from dataclasses import fields

from psycopg2.extras import Json

from .entities import Assessment, AssessmentAnswer, AssessmentQuestion, AssessmentResult


def questions(cur, assessment_id):
    cur.execute(
        """SELECT q.content_item_id AS id, ci.stable_code AS code, ci.app_domain AS domain,
                  q.revision, q.order_index, r.payload, r.source_refs, d.name AS domain_label
           FROM assessment.assessment_questions q
           JOIN assessment.content_items ci ON ci.id = q.content_item_id
           JOIN assessment.content_revisions r
             ON r.content_item_id = q.content_item_id AND r.revision = q.revision
           LEFT JOIN criteria.developmental_domains d ON d.assessment_code = ci.app_domain
           WHERE q.assessment_id = %s ORDER BY q.order_index""",
        (assessment_id,),
    )
    return cur.fetchall()


def get_attempt(cur, child_id, assessment_id, *, lock=False):
    sql = """SELECT a.*, qs.age_months
             FROM assessment.assessments a
             JOIN assessment.question_sets qs ON qs.id = a.question_set_id
             WHERE a.id = %s AND a.child_id = %s"""
    if lock:
        sql += " FOR UPDATE OF a"
    cur.execute(sql, (assessment_id, child_id))
    row = cur.fetchone()
    if row is None:
        return None
    attempt = Assessment(**{field.name: row[field.name] for field in fields(Assessment)})
    return attempt, row["age_months"]


def answers(cur, assessment_id):
    cur.execute(
        """SELECT ci.stable_code, a.answer
           FROM assessment.assessment_answers a
           JOIN assessment.content_items ci ON ci.id = a.content_item_id
           WHERE a.assessment_id = %s""",
        (assessment_id,),
    )
    return {row["stable_code"]: row["answer"] for row in cur.fetchall()}


def result_view(cur, assessment_id):
    cur.execute(
        "SELECT view_snapshot FROM assessment.assessment_results WHERE assessment_id = %s",
        (assessment_id,),
    )
    row = cur.fetchone()
    return row["view_snapshot"] if row else None


def gestational_weeks(cur, child_id):
    cur.execute("SELECT gestational_weeks FROM child.children WHERE id = %s", (child_id,))
    return cur.fetchone()["gestational_weeks"]


def published_set(cur, age):
    cur.execute(
        """SELECT qs.id, (SELECT count(*) FROM assessment.content_items ci
             WHERE ci.question_set_id = qs.id AND ci.kind = 'skill' AND ci.deleted_at IS NULL
               AND ci.is_active AND ci.published_revision IS NOT NULL) AS count
           FROM assessment.question_sets qs
           WHERE qs.age_months = %s AND qs.status = 'published' AND qs.is_active
             AND qs.deleted_at IS NULL
           ORDER BY qs.updated_at DESC, qs.id LIMIT 1""",
        (age,),
    )
    return cur.fetchone()


def in_progress_attempts(cur, child_id):
    cur.execute(
        """SELECT a.id, qs.age_months FROM assessment.assessments a
           JOIN assessment.question_sets qs ON qs.id = a.question_set_id
           WHERE a.child_id = %s AND a.status = 'in_progress' ORDER BY a.started_at DESC""",
        (child_id,),
    )
    return cur.fetchall()


def completed_attempts(cur, child_id):
    cur.execute(
        """SELECT a.id, qs.age_months FROM assessment.assessments a
           JOIN assessment.question_sets qs ON qs.id = a.question_set_id
           WHERE a.child_id = %s AND a.status = 'completed'
           ORDER BY a.completed_at DESC, a.id DESC""",
        (child_id,),
    )
    return cur.fetchall()


def history(cur, child_id, age, offset, limit):
    cur.execute(
        """SELECT a.id, qs.age_months, a.completed_at,
                  r.view_snapshot->'sections'->'overview' AS summary,
                  (SELECT count(*) FROM assessment.assessments prev
                   JOIN assessment.question_sets pqs ON pqs.id = prev.question_set_id
                   WHERE prev.child_id = a.child_id AND pqs.age_months = qs.age_months
                     AND prev.status = 'completed'
                     AND (prev.completed_at, prev.id) <= (a.completed_at, a.id)) AS attempt_number
           FROM assessment.assessments a
           JOIN assessment.question_sets qs ON qs.id = a.question_set_id
           JOIN assessment.assessment_results r ON r.assessment_id = a.id
           WHERE a.child_id = %s AND a.status = 'completed' AND (%s::int IS NULL OR qs.age_months = %s)
           ORDER BY a.completed_at DESC, a.id DESC LIMIT %s OFFSET %s""",
        (child_id, age, age, limit, offset),
    )
    return cur.fetchall()


def lock_child(cur, child_id):
    cur.execute("SELECT id FROM child.children WHERE id = %s FOR UPDATE", (child_id,))


def attempt_child(cur, assessment_id):
    cur.execute("SELECT child_id FROM assessment.assessments WHERE id = %s", (assessment_id,))
    row = cur.fetchone()
    return row["child_id"] if row else None


def lock_published_skills(cur, set_id):
    cur.execute(
        """SELECT * FROM assessment.content_items
           WHERE question_set_id = %s AND kind = 'skill' AND is_active
             AND deleted_at IS NULL AND published_revision IS NOT NULL
           ORDER BY order_index FOR SHARE""",
        (set_id,),
    )
    return cur.fetchall()


def lock_question_set(cur, set_id):
    cur.execute(
        "SELECT * FROM assessment.question_sets WHERE id = %s FOR UPDATE",
        (set_id,),
    )
    return cur.fetchone()


def content_revision(cur, item_id, revision):
    cur.execute(
        """SELECT payload, source_refs FROM assessment.content_revisions
           WHERE content_item_id = %s AND revision = %s""",
        (item_id, revision),
    )
    return cur.fetchone()


def insert_attempt(cur, entry: Assessment):
    cur.execute(
        """INSERT INTO assessment.assessments
           (id, child_id, caregiver_id, question_set_id, birth_date_used)
           VALUES (%s, %s, %s, %s, %s)""",
        (entry.id, entry.child_id, entry.caregiver_id, entry.question_set_id, entry.birth_date_used),
    )


def insert_question(cur, entry: AssessmentQuestion):
    cur.execute(
        """INSERT INTO assessment.assessment_questions
           (assessment_id, content_item_id, revision, order_index) VALUES (%s, %s, %s, %s)""",
        (entry.assessment_id, entry.content_item_id, entry.revision, entry.order_index),
    )


def upsert_answer(cur, entry: AssessmentAnswer):
    cur.execute(
        """INSERT INTO assessment.assessment_answers (assessment_id, content_item_id, answer)
           VALUES (%s, %s, %s) ON CONFLICT (assessment_id, content_item_id)
           DO UPDATE SET answer = EXCLUDED.answer, answered_at = now()""",
        (entry.assessment_id, entry.content_item_id, entry.answer),
    )


def update_responses(cur, entry: Assessment):
    cur.execute(
        """UPDATE assessment.assessments SET regression_response = %s,
           caregiver_concern = %s, update_version = %s WHERE id = %s""",
        (entry.regression_response, entry.caregiver_concern, entry.update_version, entry.id),
    )


def insert_result(cur, entry: AssessmentResult):
    cur.execute(
        """INSERT INTO assessment.assessment_results
           (assessment_id, rules_version, question_set_version, skill_content_versions,
            engine_snapshot, view_snapshot, snapshot_schema_version, idempotency_key)
           VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)""",
        (entry.assessment_id, entry.rules_version, entry.question_set_version,
         Json(entry.skill_content_versions), Json(entry.engine_snapshot), Json(entry.view_snapshot),
         entry.snapshot_schema_version, entry.idempotency_key),
    )


def update_completed(cur, entry: Assessment):
    cur.execute(
        """UPDATE assessment.assessments SET status = %s, completed_at = now(),
           update_version = %s WHERE id = %s""",
        (entry.status, entry.update_version, entry.id),
    )
