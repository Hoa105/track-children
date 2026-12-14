"""INT03 & INT04: Live PostgreSQL integration tests for PgInsightStore and PgReviewStore."""

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
from pathlib import Path
import os
from threading import Event
import uuid

import psycopg
from psycopg.rows import dict_row
import pytest
from fastapi.testclient import TestClient

from app.insights.entities import DiaryVideoInsight, InsightCompletion, StaleInsights
from app.insights.repository import PgInsightStore
from app.kdst import scorer, templates
from app.reviews.entities import ProgressReview, ReviewsForChild
from app.reviews.repository import PgReviewStore
from app.core.config import settings
from app.insights import service
from app.main import app
from app.video.frames import transcoded_path
from tests.conftest import new_insight, write_video
from tests.test_reviews import FakeWriter
from tests.test_service import FakeAnalyzer, OPTIONS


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


@pytest.fixture
def lifecycle_api(pg_conn_factory, monkeypatch, tmp_path):
    insights, reviews = PgInsightStore(pg_conn_factory), PgReviewStore(pg_conn_factory)
    token = "generated-rv07-test-token"
    monkeypatch.setattr(settings, "internal_token", token)
    monkeypatch.setattr(settings, "worker_enabled", False)
    monkeypatch.setattr(settings, "cloud_llm_enabled", True)
    monkeypatch.setattr(settings, "video_dir", str(tmp_path))
    monkeypatch.setattr(app.state, "insight_store", insights, raising=False)
    monkeypatch.setattr(app.state, "review_store", reviews, raising=False)
    monkeypatch.setattr(app.state, "review_writer", FakeWriter(), raising=False)
    return TestClient(app, headers={"X-Internal-Token": token}), insights, reviews


def test_pg_cleanup_is_idempotent_and_keeps_files_pending_on_failure(lifecycle_api, tmp_path, monkeypatch):
    client, insights, reviews = lifecycle_api
    new, other = new_insight(), new_insight()
    video, other_video = tmp_path / "pending.mp4", tmp_path / "other.mp4"
    for path in (video, transcoded_path(str(video)), other_video):
        path.write_bytes(b"fixture")
    entry = service.submit(new, str(video), insights)
    finished = service.submit(new, str(tmp_path / "finished.mp4"), insights)
    insights.complete(InsightCompletion(finished["id"], {"canAssess": True}, 4, "fake", "fake", {}))
    unaffected = service.submit(other, str(other_video), insights)
    existing = reviews.create(ProgressReview(
        child_id=new.child_id, requested_by=new.requested_by, activity_ref=None, activity_group=None,
        activity_title="Fixture", insight_ids=[entry["id"], finished["id"]], period_from=dt.date(2026, 1, 1),
        period_to=dt.date(2026, 1, 1), result={"summary": "Fixture"}, metrics=[], llm_model=None,
        prompt_version="fixture", usage={},
    ))
    path = f"/internal/children/{new.child_id}/video-insights"
    original = service._remove

    def simulated_unlink_failure(value):
        raise OSError("fixture")

    with monkeypatch.context() as changes:
        changes.setattr(service, "_remove", simulated_unlink_failure)
        with pytest.raises(OSError):
            client.delete(path)
    assert insights.get(entry["id"]) is None and reviews.get(existing["id"]) is None
    assert video.exists() and other_video.exists() and service._remove is original
    assert client.delete(path).status_code == client.delete(path).status_code == 204
    assert not video.exists() and not transcoded_path(str(video)).exists()
    assert insights.get(unaffected["id"]) and other_video.exists()
    late = client.post("/internal/video-insights", data={"meta": new.model_dump_json(by_alias=True)},
                       files={"video": ("late.mp4", b"fixture", "video/mp4")})
    assert late.status_code == 404
    assert list(tmp_path.iterdir()) == [other_video]


def test_pg_deletion_during_video_and_review_inference(lifecycle_api, tmp_path, monkeypatch):
    client, insights, reviews = lifecycle_api
    new = new_insight(group="language", metrics=[])
    waiting, resume = Event(), Event()

    class WaitingInference(FakeAnalyzer):
        def analyze(self, *args):
            waiting.set()
            assert resume.wait(10)
            return super().analyze(*args)

    def delete_during_inference(future):
        try:
            assert waiting.wait(10)
            assert client.delete(f"/internal/children/{new.child_id}/video-insights").status_code == 204
        finally:
            resume.set()
        return future.result(timeout=10)

    pending = service.submit(new, str(write_video(tmp_path / "playing.mp4", 4)), insights)
    job = insights.claim_next()
    assert job["id"] == pending["id"]
    with ThreadPoolExecutor() as executor:
        delete_during_inference(executor.submit(service.process, job, insights, WaitingInference(), OPTIONS))
    assert insights.get(pending["id"]) is None
    assert not (tmp_path / "playing.mp4").exists()

    class WaitingWriter(FakeWriter):
        def generate_text(self, *args):
            waiting.set()
            assert resume.wait(10)
            return super().generate_text(*args)

    waiting.clear()
    resume.clear()
    new = new_insight(group="language", metrics=[])
    ids = []
    for _ in range(2):
        row = service.submit(new, str(tmp_path / "already-processed.mp4"), insights)
        ids.append(str(row["id"]))
        insights.complete(InsightCompletion(row["id"], {"canAssess": True}, 4, "fake", "fake", {}))
    monkeypatch.setattr(app.state, "review_writer", WaitingWriter())
    with ThreadPoolExecutor() as executor:
        future = executor.submit(client.post, "/internal/progress-reviews", json={
            "childId": str(new.child_id), "requestedBy": str(new.requested_by), "insightIds": ids,
            "cloudConsentedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        })
        assert delete_during_inference(future).status_code == 404
    assert reviews.list_for_child(new.child_id) == []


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
