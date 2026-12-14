"""INT03 & INT04: Live PostgreSQL integration tests for PgInsightStore and PgReviewStore."""

from contextlib import contextmanager
import datetime as dt
from pathlib import Path
import os
import uuid

import psycopg
from psycopg.rows import dict_row
import pytest

from app.insights.entities import DiaryVideoInsight, InsightCompletion, StaleInsights
from app.insights.repository import PgInsightStore
from app.kdst import scorer, templates
from app.reviews.entities import ProgressReview, ReviewsForChild
from app.reviews.repository import PgReviewStore


@pytest.fixture(scope="module")
def ai_db_url():
    url = os.environ.get("AI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("AI_TEST_DATABASE_URL required for live PostgreSQL ai-service tests")
    dbname = psycopg.conninfo.conninfo_to_dict(url).get("dbname", "")
    assert dbname.endswith("_test"), "Only a dedicated *_test database may be used"
    with psycopg.connect(url) as conn:
        for path in sorted((Path(__file__).parents[1] / "migrations").glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))
        assert conn.execute(
            "SELECT to_regclass('ai_kb.kb_documents'), "
            "to_regclass('ai_vision.video_analysis_jobs'), "
            "to_regclass('ai_vision.labeling_agreement')"
        ).fetchone() == (None, None, None)
    return url


@pytest.fixture
def pg_conn_factory(ai_db_url):
    with psycopg.connect(ai_db_url, autocommit=True) as conn:
        conn.execute("TRUNCATE ai_vision.progress_reviews, ai_vision.diary_video_insights RESTART IDENTITY CASCADE")

    @contextmanager
    def _connect():
        with psycopg.connect(ai_db_url, row_factory=dict_row, autocommit=True) as conn:
            yield conn

    return _connect


def test_pg_insight_requeue_stale_recovers_only_timed_out_running_jobs(pg_conn_factory):
    store = PgInsightStore(pg_conn_factory)
    child = uuid.uuid4()
    entry = store.create(
        DiaryVideoInsight(
            child_id=child,
            requested_by=uuid.uuid4(),
            activity_ref="g0-9",
            activity_group="gross_motor",
            context={"activity": {"id": "g0-9"}},
            video_path="/tmp/stale.mp4",
            consented_at=dt.datetime.now(dt.timezone.utc),
        )
    )
    stale_time = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=25)
    with pg_conn_factory() as conn:
        conn.execute(
            "UPDATE ai_vision.diary_video_insights SET status='running', started_at=%s WHERE id=%s",
            (stale_time, entry["id"]),
        )
    recovered = store.requeue_stale(StaleInsights(older_than=dt.timedelta(minutes=15)))
    assert recovered == 1
    refreshed = store.get(entry["id"])
    assert refreshed["status"] == "pending"


def test_pg_insight_get_many_loads_kdst_metadata_for_reviews(pg_conn_factory):
    store = PgInsightStore(pg_conn_factory)
    row = store.create(DiaryVideoInsight(
        child_id=uuid.uuid4(),
        requested_by=uuid.uuid4(),
        activity_ref="g0-9",
        activity_group="gross_motor",
        context={"activity": {"id": "g0-9", "kdstItem": "B02"}},
        video_path="/tmp/kdst-test.mp4",
        consented_at=dt.datetime.now(dt.timezone.utc),
    ))
    assessment = scorer.KdstAssessment(model_version="kdst_test", item="B02", level="steady")
    result = templates.render(assessment, 45).model_dump(mode="json", by_alias=True)
    store.complete(InsightCompletion(
        row["id"], result=result, evidence=None, video_seconds=8,
        llm_model=assessment.model_version, prompt_version=templates.VERSION, usage={},
        kdst_assessment=assessment.to_json(),
    ))
    [stored] = store.get_many([row["id"]])
    assert stored["result"] == result
    assert stored["prompt_version"] == "kdst-template-6"
    assert stored["kdst_assessment"] == assessment.to_json()


def test_pg_review_store_create_find_list_and_delete(pg_conn_factory):
    store = PgReviewStore(pg_conn_factory)
    child = uuid.uuid4()
    id1, id2 = sorted([uuid.uuid4(), uuid.uuid4()])
    created = store.create(
        ProgressReview(
            child_id=child,
            requested_by=uuid.uuid4(),
            activity_ref="g0-9",
            activity_group="gross_motor",
            activity_title="Bật nhảy",
            insight_ids=[id1, id2],
            period_from=dt.date(2026, 10, 1),
            period_to=dt.date(2026, 10, 15),
            result={"summary": "Tốt"},
            metrics=[{"key": "jump_count", "change": 2}],
            llm_model="fake-model",
            prompt_version="progress-review-v3",
            usage={},
        )
    )
    found = store.find(child, [id1, id2], "progress-review-v3")
    assert found is not None and found["id"] == created["id"]
    assert store.find(child, [id1, id2], "other-version") is None
    assert len(store.list_for_child(child, activity_ref="g0-9")) == 1
    assert store.list_for_child(child, activity_ref="other") == []
    store.delete_for_child(ReviewsForChild(child_id=child))
    assert store.get(created["id"]) is None
