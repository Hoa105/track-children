"""Lưu trữ đánh giá tổng hợp trong ai_vision.progress_reviews."""

from typing import Protocol
from uuid import UUID

from psycopg.types.json import Jsonb

from app.core.db import connect
from app.reviews.entities import ProgressReview, ReviewsForChild

COLUMNS = """
    id, child_id, requested_by, activity_ref, activity_group, activity_title, insight_ids,
    period_from, period_to, result, metrics, llm_model, prompt_version, created_at
"""


class ReviewStore(Protocol):
    def create(self, review: ProgressReview) -> dict: ...
    def find(self, child_id: UUID, insight_ids: list[UUID], prompt_version: str) -> dict | None: ...
    def get(self, review_id: UUID) -> dict | None: ...
    def list_for_child(self, child_id: UUID, activity_ref: str | None = None) -> list[dict]: ...
    def delete_for_child(self, target: ReviewsForChild) -> None: ...


class PgReviewStore:
    def __init__(self, connection_factory=connect):
        self._connect = connection_factory

    def create(self, review: ProgressReview) -> dict:
        with self._connect() as conn:
            return conn.execute(
                f"""
                INSERT INTO ai_vision.progress_reviews
                  (child_id, requested_by, activity_ref, activity_group, activity_title,
                   insight_ids, period_from, period_to, result, metrics, llm_model,
                   prompt_version, usage)
                VALUES (%(child_id)s, %(requested_by)s, %(activity_ref)s, %(activity_group)s,
                        %(activity_title)s, %(insight_ids)s, %(period_from)s, %(period_to)s,
                        %(result)s, %(metrics)s, %(llm_model)s, %(prompt_version)s, %(usage)s)
                RETURNING {COLUMNS}
                """,
                {
                    "child_id": review.child_id,
                    "requested_by": review.requested_by,
                    "activity_ref": review.activity_ref,
                    "activity_group": review.activity_group,
                    "activity_title": review.activity_title,
                    "insight_ids": list(review.insight_ids),
                    "period_from": review.period_from,
                    "period_to": review.period_to,
                    "result": Jsonb(review.result),
                    "metrics": Jsonb(review.metrics),
                    "llm_model": review.llm_model,
                    "prompt_version": review.prompt_version,
                    "usage": Jsonb(review.usage),
                },
            ).fetchone()

    def find(self, child_id, insight_ids, prompt_version):
        with self._connect() as conn:
            return conn.execute(
                f"""
                SELECT {COLUMNS} FROM ai_vision.progress_reviews
                WHERE child_id = %s AND prompt_version = %s AND insight_ids = %s::uuid[]
                ORDER BY created_at DESC LIMIT 1
                """,
                (child_id, prompt_version, insight_ids),
            ).fetchone()

    def get(self, review_id):
        with self._connect() as conn:
            return conn.execute(
                f"SELECT {COLUMNS} FROM ai_vision.progress_reviews WHERE id = %s", (review_id,)
            ).fetchone()

    def list_for_child(self, child_id, activity_ref=None):
        with self._connect() as conn:
            return conn.execute(
                f"""
                SELECT {COLUMNS} FROM ai_vision.progress_reviews
                WHERE child_id = %s AND (%s::text IS NULL OR activity_ref = %s)
                ORDER BY created_at DESC LIMIT 100
                """,
                (child_id, activity_ref, activity_ref),
            ).fetchall()

    def delete_for_child(self, target: ReviewsForChild):
        with self._connect() as conn:
            conn.execute("DELETE FROM ai_vision.progress_reviews WHERE child_id = %s", (target.child_id,))
