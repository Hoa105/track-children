"""Opt-in integration test. Use a disposable PostgreSQL instance with pgvector."""
from contextlib import closing
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg2
from psycopg2 import errors, sql
import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import merge_ai_database as merge
from migrate_system import DATABASES, managed_sql


@pytest.fixture
def databases():
    dsn = os.getenv("TRACK_SHARED_AI_TEST_DSN")
    if not dsn:
        if os.getenv("TRACK_REQUIRE_SHARED_AI_TEST") == "true":
            pytest.fail("Mandatory shared database suite requires TRACK_SHARED_AI_TEST_DSN")
        pytest.skip("TRACK_SHARED_AI_TEST_DSN must point to a disposable PostgreSQL instance")
    names = [f"shared_ai_test_{uuid4().hex[:12]}" for _ in range(2)]
    with closing(psycopg2.connect(dsn)) as admin:
        admin.autocommit = True
        created = []
        try:
            with admin.cursor() as cur:
                for name in names:
                    cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
                    created.append(name)
            yield [psycopg2.extensions.make_dsn(dsn, dbname=name) for name in names]
        finally:
            with admin.cursor() as cur:
                for name in created:
                    cur.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def migrate(cur, target):
    cur.execute("CREATE TABLE public.schema_migrations (version text PRIMARY KEY)")
    if target == "backend":
        cur.execute("SET LOCAL app.auth_025_approved = 'true'; SET LOCAL app.auth_026_approved = 'true'")
    for path in sorted(DATABASES[target].directory.glob("*.sql")):
        cur.execute(managed_sql(path.read_text(encoding="utf-8-sig")) + "\nSELECT 1;")
        cur.execute("INSERT INTO public.schema_migrations VALUES (%s)", (path.stem,))


def insight(cur, child, account, activity, video_path=None):
    cur.execute("""
        INSERT INTO ai_vision.diary_video_insights
        (child_id, requested_by, activity_ref, activity_group, context, status, consented_at, video_path)
        VALUES (%s, %s, %s, 'gross_motor', '{}', 'pending', now(), %s) RETURNING id::text
    """, (child, account, activity, video_path))
    return cur.fetchone()[0]


def review(cur, child, account, ids):
    cur.execute("""
        INSERT INTO ai_vision.progress_reviews
        (child_id, requested_by, activity_group, activity_title, insight_ids,
         period_from, period_to, result, prompt_version)
        VALUES (%s, %s, 'gross_motor', 'Activity', %s::uuid[], now(), now(), '{}', 'v1')
        RETURNING id::text
    """, (child, account, sorted(ids)))
    return cur.fetchone()[0]


def check_ai_store(tmp_path, role_dsn, code, *args):
    subprocess.run(
        [sys.executable, "-c", code, *args], cwd=tmp_path, check=True, timeout=30,
        env={**os.environ, "PYTHONPATH": str(merge.AI), "DATABASE_URL": role_dsn},
    )


def test_copy_constraints_and_cleanup(databases, monkeypatch, tmp_path):
    backend, legacy = databases
    video = tmp_path / "synthetic.mp4"
    video.write_bytes(b"synthetic video")
    legacy_video = tmp_path / "legacy.mp4"
    legacy_video.mkdir()
    cleanup = ("from pathlib import Path; import sys; "
               "from app.insights.repository import PgInsightStore; "
               "assert PgInsightStore().cleanup_once(Path(sys.argv[1]))")
    tombstone = str(uuid4())
    monkeypatch.setenv("TRACK_LEGACY_AI_DSN", legacy)
    role_password = os.getenv("TRACK_SHARED_AI_TEST_ROLE_PASSWORD", "test-only-ai-role-password")
    monkeypatch.setenv("TRACK_SHARED_AI_DB_PASSWORD", role_password)
    with closing(psycopg2.connect(backend)) as dst, closing(psycopg2.connect(legacy)) as src:
        with dst, dst.cursor() as cur:
            migrate(cur, "backend")
            cur.execute("""
                INSERT INTO account.users (email, password_hash, display_name, status)
                VALUES ('shared-test@example.com', 'test', 'Test', 'active') RETURNING id::text
            """)
            account = cur.fetchone()[0]
            cur.execute("""
                INSERT INTO child.children (owner_user_id, full_name, date_of_birth, gender)
                VALUES (%s, 'First', '2024-01-01', 'male'), (%s, 'Other', '2024-01-01', 'female')
                RETURNING id::text
            """, (account, account))
            child, other_child = [row[0] for row in cur.fetchall()]
            cur.execute("""
                INSERT INTO activity.activities (title, content, activity_type, age_from_months, age_to_months)
                VALUES ('Activity', 'Content', 'play', 1, 60) RETURNING id::text
            """)
            activity = cur.fetchone()[0]

        with src, src.cursor() as cur:
            migrate(cur, "ai")
            first = insight(cur, child, account, activity, str(video))
            second = insight(cur, child, account, "mobile-activity")
            other = insight(cur, other_child, account, "mobile-activity")
            existing = review(cur, child, account, [first, second])
            cur.execute("INSERT INTO ai_vision.deleted_children (child_id) VALUES (%s)", (tombstone,))
            cur.execute("INSERT INTO ai_vision.deleted_child_videos VALUES (%s, %s)",
                        (tombstone, str(legacy_video)))

        with dst, dst.cursor() as cur:
            cur.execute("""
                INSERT INTO diary.diary_entries (child_id, author_id, video_insight)
                VALUES (%s, %s, jsonb_build_object('id', %s::text)), (%s, %s, jsonb_build_object('id', %s::text))
            """, (child, account, first, child, account, other))
            merge.configure(cur, target=True)
            merge.prepare(cur)
            merge.transfer(cur)
            merge.prepare(cur)
            merge.transfer(cur)

        with src, src.cursor() as cur:
            cur.execute("UPDATE ai_vision.progress_reviews SET activity_title = 'source changed' WHERE id = %s",
                        (existing,))
        with pytest.raises(ValueError, match="Destination differs"), dst, dst.cursor() as cur:
            merge.configure(cur, target=True)
            merge.transfer(cur)
        with dst, dst.cursor() as cur:
            cur.execute("SELECT activity_title FROM ai_vision.progress_reviews WHERE id = %s", (existing,))
            assert cur.fetchone() == ("Activity",)

        with dst, dst.cursor() as cur:
            merge.configure(cur, target=True)
            merge.constraints(cur)
            merge.constraints(cur)
            cur.execute("SELECT child_id::text, video_path FROM ai_vision.deleted_child_videos")
            assert cur.fetchall() == [(tombstone, str(legacy_video))]
            cur.execute("SELECT activity_id::text FROM ai_vision.diary_video_insights WHERE id = %s", (first,))
            assert cur.fetchone()[0] == activity
            cur.execute("SELECT activity_id FROM ai_vision.diary_video_insights WHERE id = %s", (second,))
            assert cur.fetchone()[0] is None
            cur.execute("SELECT insight_id::text FROM diary.diary_entries WHERE insight_id IS NOT NULL")
            assert cur.fetchall() == [(first,)]
            cur.execute("SELECT insight_id::text FROM ai_vision.progress_review_insights WHERE review_id = %s",
                        (existing,))
            assert {row[0] for row in cur.fetchall()} == {first, second}

        role_dsn = psycopg2.extensions.make_dsn(
            backend, user=merge.APP_ROLE, password=role_password)
        monkeypatch.setenv("TRACK_SHARED_AI_DATABASE_URL", role_dsn)
        with dst, dst.cursor() as cur:
            merge.preflight(cur, require_constraints=True)
        monkeypatch.setenv("TRACK_SHARED_AI_DATABASE_URL", backend)
        with pytest.raises(ValueError, match="restricted role"), dst, dst.cursor() as cur:
            merge.preflight(cur)
        with closing(psycopg2.connect(role_dsn)) as ai:
            with pytest.raises(errors.InsufficientPrivilege), ai, ai.cursor() as cur:
                cur.execute("SELECT email FROM account.users")
            with pytest.raises(errors.ForeignKeyViolation), ai, ai.cursor() as cur:
                review(cur, child, account, [first, other])
            with pytest.raises(errors.CheckViolation) as denied, ai, ai.cursor() as cur:
                insight(cur, tombstone, account, "mobile-activity")
            assert denied.value.diag.constraint_name == "ai_child_deleted"
            check_ai_store(tmp_path, role_dsn, cleanup, str(tmp_path))
            assert legacy_video.is_dir()
            with ai, ai.cursor() as cur:
                cur.execute("SELECT available_at > now() FROM ai_vision.video_cleanup WHERE video_path = %s",
                            (str(legacy_video),))
                assert cur.fetchone() == (True,)
                cur.execute("SELECT count(*) FROM ai_vision.deleted_child_videos")
                assert cur.fetchone()[0] == 1
                cur.execute("UPDATE ai_vision.video_cleanup SET available_at = now() WHERE video_path = %s",
                            (str(legacy_video),))
            legacy_video.rmdir()
            legacy_video.write_bytes(b"legacy pending cleanup")
            check_ai_store(tmp_path, role_dsn, cleanup, str(tmp_path))
            assert not legacy_video.exists()
            with ai, ai.cursor() as cur:
                cur.execute("SELECT child_id::text FROM ai_vision.deleted_children")
                assert cur.fetchall() == [(tombstone,)]
                cur.execute("SELECT count(*) FROM ai_vision.deleted_child_videos")
                assert cur.fetchone()[0] == 0
            with ai, ai.cursor() as cur:
                third = insight(cur, child, account, activity)
                review(cur, child, account, [first, third])
            with dst, dst.cursor() as cur:
                cur.execute("UPDATE child.children SET deleted_at = now() WHERE id = %s", (child,))
            with pytest.raises(errors.CheckViolation), ai, ai.cursor() as cur:
                insight(cur, child, account, "mobile-activity")
            with ai, ai.cursor() as cur:
                cur.execute("SELECT ai_vision.purge_one_deleted_child()")
                assert cur.fetchone()[0]
                cur.execute("SELECT ai_vision.purge_one_deleted_child()")
                assert not cur.fetchone()[0]
                cur.execute("SELECT video_path FROM ai_vision.video_cleanup")
                assert cur.fetchall() == [(str(video),)]
                cur.execute("SELECT id::text FROM ai_vision.diary_video_insights")
                assert cur.fetchall() == [(other,)]
                cur.execute("SELECT count(*) FROM ai_vision.progress_reviews")
                assert cur.fetchone()[0] == 0
            with dst, dst.cursor() as cur:
                cur.execute("SELECT video_insight, insight_id FROM diary.diary_entries")
                assert cur.fetchall() == [(None, None), (None, None)]
            check_ai_store(tmp_path, role_dsn, cleanup, str(tmp_path))
            assert not video.exists()
            with ai, ai.cursor() as cur:
                cur.execute("SELECT count(*) FROM ai_vision.video_cleanup")
                assert cur.fetchone()[0] == 0


def test_fresh_shared_database_worker_claim_and_restart(databases, monkeypatch, tmp_path):
    backend, _ = databases
    password = os.getenv("TRACK_SHARED_AI_TEST_ROLE_PASSWORD", "test-only-ai-role-password")
    monkeypatch.setenv("TRACK_SHARED_AI_DB_PASSWORD", password)
    with closing(psycopg2.connect(backend)) as dst, dst, dst.cursor() as cur:
        migrate(cur, "backend")
        merge.configure(cur, target=True)
        merge.prepare(cur)
        merge.constraints(cur)
        cur.execute("""
            SELECT count(*) FROM pg_constraint c JOIN pg_class r ON r.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = r.relnamespace
            WHERE c.contype = 'f' AND c.convalidated
              AND (n.nspname = 'ai_vision' OR c.conname = 'diary_entries_insight_fk')
        """)
        assert cur.fetchone()[0] == 9
        cur.execute("""
            INSERT INTO account.users (email, password_hash, display_name, status)
            VALUES ('worker-test@example.invalid', 'test', 'Worker test', 'active') RETURNING id::text
        """)
        account = cur.fetchone()[0]
        cur.execute("""
            INSERT INTO child.children (owner_user_id, full_name, date_of_birth, gender)
            VALUES (%s, 'Worker test', '2024-01-01', 'female') RETURNING id::text
        """, (account,))
        job = insight(cur, cur.fetchone()[0], account, "mobile-activity")

    role_dsn = psycopg2.extensions.make_dsn(backend, user=merge.APP_ROLE, password=password)
    check_ai_store(tmp_path, role_dsn, """
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID
import sys
from app.insights.entities import StaleInsights
from app.insights.repository import PgInsightStore

job_id = UUID(sys.argv[1])
ready = Barrier(2, timeout=5)

def claim():
    ready.wait()
    job = PgInsightStore().claim_next()
    return job['id'] if job else None

with ThreadPoolExecutor(max_workers=2) as workers:
    attempts = [workers.submit(claim) for _ in range(2)]
    assert [job for attempt in attempts if (job := attempt.result()) is not None] == [job_id]

store = PgInsightStore()
assert store.requeue_stale(StaleInsights(timedelta(minutes=15))) == 0
""", job)
    with closing(psycopg2.connect(backend)) as dst, dst, dst.cursor() as cur:
        cur.execute("""
            UPDATE ai_vision.diary_video_insights SET started_at = now() - interval '20 minutes'
            WHERE id = %s
        """, (job,))
    check_ai_store(tmp_path, role_dsn, """
from datetime import timedelta
from uuid import UUID
import sys
from app.insights.entities import StaleInsights
from app.insights.repository import PgInsightStore

store = PgInsightStore()
assert store.requeue_stale(StaleInsights(timedelta(minutes=15))) == 1
resumed = store.claim_next()
assert resumed['id'] == UUID(sys.argv[1])
assert resumed['attempts'] == 2
assert store.claim_next() is None
""", job)
