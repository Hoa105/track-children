"""Lưu trữ job / kết quả trong ai_vision.diary_video_insights."""

import logging
from pathlib import Path
from typing import Protocol
from uuid import UUID

from psycopg.types.json import Jsonb

from app.core.db import connect
from app.insights.entities import (
    DiaryVideoInsight, InsightClaim, InsightCompletion, InsightFailure, InsightRejection,
    InsightRetry, InsightsForChild, InsightVideoRemoval, RetryFailedInsight, StaleInsights,
)

log = logging.getLogger(__name__)

COLUMNS = """
    id, child_id, requested_by, activity_ref, activity_group, context, video_path,
    video_seconds, status, attempts, run_after, evidence, result, error, message, created_at, finished_at
"""


class InsightStore(Protocol):
    def create(self, entry: DiaryVideoInsight) -> dict: ...
    def get(self, insight_id: UUID) -> dict | None: ...
    def get_many(self, insight_ids: list[UUID]) -> list[dict]: ...
    def claim_next(self, claim: InsightClaim = InsightClaim()) -> dict | None: ...
    def requeue_stale(self, target: StaleInsights) -> int: ...
    def complete(self, outcome: InsightCompletion) -> None: ...
    def reject(self, outcome: InsightRejection) -> None: ...
    def retry_later(self, outcome: InsightRetry) -> None: ...
    def retry_failed(self, retry: RetryFailedInsight) -> dict | None: ...
    def fail(self, outcome: InsightFailure) -> None: ...
    def clear_video(self, target: InsightVideoRemoval) -> None: ...
    def delete_for_child(self, target: InsightsForChild) -> list[str]: ...
    def acknowledge_deleted_video(self, target: InsightsForChild, path: str) -> None: ...


class PgInsightStore:
    def __init__(self, connection_factory=connect):
        self._connect = connection_factory

    def create(self, entry: DiaryVideoInsight) -> dict:
        with self._connect() as conn:
            return conn.execute(
                f"""
                INSERT INTO ai_vision.diary_video_insights
                  (child_id, requested_by, activity_ref, activity_group, context,
                   video_path, consented_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING {COLUMNS}
                """,
                (
                    entry.child_id,
                    entry.requested_by,
                    entry.activity_ref,
                    entry.activity_group,
                    Jsonb(entry.context),
                    entry.video_path,
                    entry.consented_at,
                ),
            ).fetchone()

    def get(self, insight_id: UUID) -> dict | None:
        with self._connect() as conn:
            return conn.execute(
                f"SELECT {COLUMNS} FROM ai_vision.diary_video_insights WHERE id = %s",
                (insight_id,),
            ).fetchone()

    def get_many(self, insight_ids: list[UUID]) -> list[dict]:
        with self._connect() as conn:
            return conn.execute(
                f"SELECT {COLUMNS} FROM ai_vision.diary_video_insights WHERE id = ANY(%s)",
                (list(insight_ids),),
            ).fetchall()

    def claim_next(self, claim: InsightClaim = InsightClaim()) -> dict | None:
        with self._connect() as conn:
            return conn.execute(
                f"""
                UPDATE ai_vision.diary_video_insights
                SET status = %s, attempts = attempts + 1, started_at = now()
                WHERE id = (
                    SELECT id FROM ai_vision.diary_video_insights
                    WHERE status = 'pending' AND run_after <= now()
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING {COLUMNS}
                """,
                (claim.status,),
            ).fetchone()

    def requeue_stale(self, target: StaleInsights) -> int:
        with self._connect() as conn:
            return conn.execute(
                """
                UPDATE ai_vision.diary_video_insights
                SET status = 'pending', run_after = now()
                WHERE status = 'running' AND started_at < now() - %s
                """,
                (target.older_than,),
            ).rowcount

    def complete(self, outcome: InsightCompletion) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_vision.diary_video_insights
                SET status = 'done', result = %s, evidence = %s, video_seconds = %s,
                    llm_model = %s, prompt_version = %s, usage = %s, kdst_assessment = %s,
                    error = NULL, message = NULL, finished_at = now()
                WHERE id = %s
                """,
                (Jsonb(outcome.result), Jsonb(outcome.evidence) if outcome.evidence else None,
                 outcome.video_seconds, outcome.llm_model, outcome.prompt_version, Jsonb(outcome.usage),
                 Jsonb(outcome.kdst_assessment) if outcome.kdst_assessment else None, outcome.id),
            )

    def reject(self, outcome: InsightRejection) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_vision.diary_video_insights
                SET status = 'rejected', message = %s, video_seconds = %s, finished_at = now()
                WHERE id = %s
                """,
                (outcome.message, outcome.video_seconds, outcome.id),
            )

    def retry_later(self, outcome: InsightRetry) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_vision.diary_video_insights
                SET status = 'pending', error = %s, run_after = %s
                WHERE id = %s
                """,
                (outcome.error, outcome.run_after, outcome.id),
            )

    def retry_failed(self, retry: RetryFailedInsight) -> dict | None:
        with self._connect() as conn:
            return conn.execute(
                f"""
                UPDATE ai_vision.diary_video_insights
                SET status = 'pending', attempts = 0, requested_by = %s,
                    video_path = %s, consented_at = now(), created_at = now(), run_after = now(),
                    started_at = NULL, finished_at = NULL, error = NULL, message = NULL
                WHERE id = %s AND child_id = %s AND finished_at = %s
                  AND status = 'failed' AND video_path IS NULL
                RETURNING {COLUMNS}
                """,
                (retry.requested_by, retry.video_path, retry.id, retry.child_id, retry.finished_at),
            ).fetchone()

    def fail(self, outcome: InsightFailure) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE ai_vision.diary_video_insights
                SET status = 'failed', error = %s, message = %s, finished_at = now()
                WHERE id = %s
                """,
                (outcome.error, outcome.message, outcome.id),
            )

    def clear_video(self, target: InsightVideoRemoval) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE ai_vision.diary_video_insights SET video_path = NULL WHERE id = %s",
                (target.id,),
            )

    def delete_for_child(self, target: InsightsForChild) -> list[str]:
        with self._connect() as conn:
            conn.execute("SELECT ai_vision.lock_child_deletion(%s)", (target.child_id,))
            conn.execute("""
                INSERT INTO ai_vision.deleted_children (child_id)
                VALUES (%s) ON CONFLICT DO NOTHING
            """, (target.child_id,))
            conn.execute("DELETE FROM ai_vision.progress_reviews WHERE child_id = %s", (target.child_id,))
            conn.execute("""
                WITH removed AS (
                    DELETE FROM ai_vision.diary_video_insights WHERE child_id = %s RETURNING video_path
                )
                INSERT INTO ai_vision.deleted_child_videos (child_id, video_path)
                SELECT %s, video_path FROM removed WHERE video_path IS NOT NULL ON CONFLICT DO NOTHING
            """, (target.child_id, target.child_id))
            rows = conn.execute(
                "SELECT video_path FROM ai_vision.deleted_child_videos WHERE child_id = %s",
                (target.child_id,),
            ).fetchall()
        return [r["video_path"] for r in rows]

    def acknowledge_deleted_video(self, target: InsightsForChild, path: str) -> None:
        with self._connect() as conn:
            conn.execute("""
                DELETE FROM ai_vision.deleted_child_videos WHERE child_id = %s AND video_path = %s
            """, (target.child_id, path))

    def cleanup_once(self, video_dir: Path) -> bool:
        with self._connect() as conn:
            ready = conn.execute(
                "SELECT to_regprocedure('ai_vision.purge_one_deleted_child()') IS NOT NULL AS ready"
            ).fetchone()["ready"]
            if not ready:
                return False
            purged = conn.execute(
                "SELECT ai_vision.purge_one_deleted_child() AS purged"
            ).fetchone()["purged"]
        with self._connect() as conn:
            row = conn.execute("""
                SELECT video_path FROM ai_vision.video_cleanup
                WHERE available_at <= now() ORDER BY available_at, video_path
                LIMIT 1 FOR UPDATE SKIP LOCKED
            """).fetchone()
            if row is None:
                return purged
            path = Path(row["video_path"])
            try:
                if path.parent.resolve() != video_dir.resolve():
                    raise ValueError("queued video is outside the configured directory")
                path.unlink(missing_ok=True)
            except (OSError, ValueError):
                log.warning("Could not remove a queued video, will retry")
                conn.execute("""
                    UPDATE ai_vision.video_cleanup SET available_at = now() + interval '30 seconds'
                    WHERE video_path = %s
                """, (row["video_path"],))
            else:
                conn.execute("DELETE FROM ai_vision.deleted_child_videos WHERE video_path = %s", (row["video_path"],))
                conn.execute("DELETE FROM ai_vision.video_cleanup WHERE video_path = %s", (row["video_path"],))
            return True
