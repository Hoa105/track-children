"""Recoverable delivery of child deletion requests to AI service."""

import logging
from threading import Event, Thread
from uuid import uuid4

from app.core.database import transaction
from app.features.children import media_cleanup
from app.shared.clients.ai_service import AiServiceError, delete_child_insights

log = logging.getLogger(__name__)


def deliver_one(connect=transaction, delete=delete_child_insights) -> bool:
    lease = uuid4()
    with connect() as db:
        task = db.execute(
            """
            UPDATE child.ai_cleanup
            SET lease_id = %s, available_at = now() + interval '1 minute', attempts = attempts + 1
            WHERE child_id = (
                SELECT child_id FROM child.ai_cleanup
                WHERE status <> 'done' AND available_at <= now()
                ORDER BY available_at, child_id FOR UPDATE SKIP LOCKED LIMIT 1
            )
            RETURNING child_id, attempts
            """, (lease,),
        ).fetchone()
    if task is None:
        return False
    child_id = task["child_id"]
    try:
        delete(child_id)
    except AiServiceError as error:
        delay = min(3600, 5 * 2 ** min(10, task["attempts"] - 1))
        with connect() as db:
            db.execute(
                """UPDATE child.ai_cleanup SET status = 'failed', lease_id = NULL,
                   last_error = %s, available_at = now() + %s * interval '1 second'
                   WHERE child_id = %s AND lease_id = %s""",
                (f"HTTP {error.status_code}", delay, child_id, lease),
            )
    else:
        with connect() as db:
            db.execute(
                """UPDATE child.ai_cleanup SET status = 'done', lease_id = NULL,
                   last_error = NULL, completed_at = now()
                   WHERE child_id = %s AND lease_id = %s""", (child_id, lease),
            )
    return True


def start_worker(*, ai_enabled: bool = True) -> tuple[Event, Thread]:
    stop = Event()
    deliveries = (deliver_one, media_cleanup.deliver_one) if ai_enabled else (media_cleanup.deliver_one,)

    def run():
        while not stop.is_set():
            worked = False
            for deliver in deliveries:
                try:
                    worked = deliver() or worked
                except Exception as error:
                    log.warning("Child cleanup worker will retry (%s)", type(error).__name__)
            if not worked:
                stop.wait(5)

    thread = Thread(target=run, daemon=True, name="child-ai-cleanup")
    thread.start()
    return stop, thread
