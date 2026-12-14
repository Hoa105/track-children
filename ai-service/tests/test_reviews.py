import datetime as dt
from copy import deepcopy
import json
import uuid

import pytest
from app.insights.service import submit
from fastapi.testclient import TestClient

from app.core.config import settings
from app.kdst import scorer, templates
from app.llm.client import Analysis, TransientLLMError
from app.main import app
from app.reviews import prompts
from app.schemas.review import ReviewResult
from tests.conftest import new_insight

TOKEN = "test-internal-token"
HEADERS = {"X-Internal-Token": TOKEN}
CHILD = uuid.uuid4()
RESULT = ReviewResult(
    summary="Qua ba lần quay, bé nhảy tự tin hơn.",
    progress=["Lần đầu bé cần vịn tay, những lần sau bé tự nhảy."],
    keep_practicing=["Tiếp đất nhẹ bằng hai chân."],
    next_steps=["Đặt sợi dây trên sàn để bé nhảy qua.", "Khen bé sau mỗi lần nhảy."],
    stage="Bé đang chuyển từ nhảy vịn tay sang tự nhảy.",
    next_recording="Khoảng 2 tuần nữa.",
)


class FakeWriter:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def generate_text(self, system, text, schema, result_type, prompt_version):
        self.calls.append(text)
        if self.error:
            raise self.error
        return Analysis(result=RESULT, model="fake-model", prompt_version=prompt_version, usage={})


@pytest.fixture
def writer():
    return FakeWriter()


@pytest.fixture
def client(store, review_store, writer, monkeypatch):
    monkeypatch.setattr(settings, "internal_token", TOKEN)
    monkeypatch.setattr(settings, "worker_enabled", False)
    monkeypatch.setattr(settings, "cloud_llm_enabled", True)
    app.state.insight_store = store
    app.state.review_store = review_store
    app.state.review_writer = writer
    with TestClient(app) as c:
        yield c
    del app.state.insight_store, app.state.review_store, app.state.review_writer


def done(store, days_ago, jumps=None, child=CHILD, group="gross_motor", can_assess=True,
         status="done", activity="g0-9"):
    new = new_insight(group=group)
    new.child_id = child
    new.context.activity.id = activity
    row = submit(new, "/tmp/clip.mp4", store)
    evidence = None
    if jumps is not None:
        evidence = {"available": True, "detectionRatio": 0.9,
                    "metrics": [{"key": "jump_count", "label": "Số lần bật nhảy",
                                 "value": jumps, "unit": "lần"}]}
    store.rows[row["id"]].update(
        status=status,
        created_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago),
        evidence=evidence,
        result={"canAssess": can_assess, "observations": [f"Quan sát {days_ago} ngày trước"],
                "comment": "Bé thích thú.", "positives": [], "nextSteps": [],
                "seeSpecialist": False, "specialistNote": ""},
    )
    return row["id"]


def post(client, ids, child=CHILD, *, consent=True):
    return client.post("/internal/progress-reviews", headers=HEADERS, json={
        "childId": str(child), "requestedBy": str(uuid.uuid4()), "insightIds": [str(i) for i in ids],
        "cloudConsentedAt": dt.datetime.now(dt.timezone.utc).isoformat() if consent else None,
    })


def test_cloud_review_requires_consent_and_enabled_provider(client, store, writer, review_store, monkeypatch):
    ids = [done(store, 10), done(store, 2)]
    assert post(client, ids, consent=False).status_code == 428 and not writer.calls
    monkeypatch.setattr(settings, "cloud_llm_enabled", False)
    assert post(client, ids).status_code == 503 and not writer.calls
    monkeypatch.setattr(settings, "cloud_llm_enabled", True)
    assert post(client, ids).status_code == 201 and len(writer.calls) == 1
    assert next(iter(review_store.rows.values()))["usage"]["cloudConsentedAt"]


def test_review_summarizes_in_time_order_with_metric_trend(client, store, writer):
    ids = [done(store, 3, jumps=5), done(store, 30, jumps=2), done(store, 14, jumps=3)]
    response = post(client, ids)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["activityRef"] == "g0-9" and body["activityTitle"] == "Nhảy tại chỗ hai chân"
    assert body["result"]["keepPracticing"] == RESULT.keep_practicing
    assert body["result"]["stage"] == RESULT.stage
    assert body["result"]["nextRecording"] == RESULT.next_recording
    assert body["result"]["activities"] == ["Nhảy tại chỗ hai chân"]  # từ dữ liệu, không từ AI
    assert body["periodFrom"] < body["periodTo"]

    [trend] = body["metrics"]
    assert [p["value"] for p in trend["points"]] == [2, 3, 5]  # cũ → mới
    assert trend["change"] == 3

    data = json.loads(writer.calls[0].split("\n", 1)[1].rsplit("\n", 1)[0])
    sessions = data["cac_lan_quay"]
    assert [s["quan_sat"][0] for s in sessions] == [
        "Quan sát 30 ngày trước", "Quan sát 14 ngày trước", "Quan sát 3 ngày trước"]
    assert sessions[0]["so_do_tu_dong"][0]["gia_tri"] == 2


def test_same_videos_reuse_previous_review(client, store, writer):
    ids = [done(store, 10), done(store, 2)]
    first = post(client, ids).json()
    again = post(client, list(reversed(ids))).json()
    assert again["id"] == first["id"]
    assert len(writer.calls) == 1


def test_other_childs_video_is_not_found(client, store, writer):
    ids = [done(store, 10), done(store, 2, child=uuid.uuid4())]
    assert post(client, ids).status_code == 404
    assert post(client, [done(store, 1), uuid.uuid4()]).status_code == 404
    assert writer.calls == []


@pytest.mark.parametrize("bad", [{"can_assess": False}, {"status": "rejected"}])
def test_rejects_unusable_videos(client, store, writer, bad):
    ids = [done(store, 10), done(store, 2, **bad)]
    assert post(client, ids).status_code == 422
    assert writer.calls == []


def test_needs_two_distinct_videos(client, store):
    one = done(store, 1)
    assert post(client, [one]).status_code == 422
    assert post(client, [one, one]).status_code == 422


def test_mixed_activities_same_group_use_group_title(client, store):
    ids = [done(store, 10, activity="g0-1"), done(store, 2, activity="g0-9")]
    body = post(client, ids).json()
    assert body["activityRef"] is None and body["activityTitle"] == "Nhóm Vận động thô"


def test_all_activities_in_one_review_keep_metrics_apart(client, store, writer):
    ids = [done(store, 20, jumps=2), done(store, 10, jumps=4, activity="g0-1"),
           done(store, 5, group="language", activity="g2-3"), done(store, 1, jumps=5)]
    response = post(client, ids)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["activityRef"] is None and body["activityGroup"] is None
    assert body["activityTitle"] == "Tất cả hoạt động"
    assert len(body["insightIds"]) == 4
    trends = {t["key"]: [p["value"] for p in t["points"]] for t in body["metrics"]}
    assert trends == {"g0-9:jump_count": [2, 5], "g0-1:jump_count": [4]}

    data = json.loads(writer.calls[0].split("\n", 1)[1].rsplit("\n", 1)[0])
    assert data["pham_vi"] == "Tất cả hoạt động"
    assert len(data["nhom_hoat_dong"]) == 2  # vận động thô + ngôn ngữ


def test_ai_busy_returns_503_and_saves_nothing(client, store, review_store, writer):
    writer.error = TransientLLMError("overloaded")
    assert post(client, [done(store, 10), done(store, 2)]).status_code == 503
    assert review_store.rows == {}


def test_list_get_and_delete_with_child(client, store, review_store):
    review = post(client, [done(store, 10), done(store, 2)]).json()
    listed = client.get(f"/internal/children/{CHILD}/progress-reviews", headers=HEADERS,
                        params={"activity_ref": "g0-9"}).json()
    assert [r["id"] for r in listed] == [review["id"]]
    assert client.get(f"/internal/children/{CHILD}/progress-reviews",
                      headers=HEADERS, params={"activity_ref": "other"}).json() == []
    path = f"/progress-reviews/{review['id']}"
    assert client.get(f"/internal/children/{CHILD}{path}", headers=HEADERS).status_code == 200
    assert client.get(f"/internal/children/{uuid.uuid4()}{path}", headers=HEADERS).status_code == 404

    assert client.delete(f"/internal/children/{CHILD}/video-insights", headers=HEADERS).status_code == 204
    assert review_store.rows == {} and store.rows == {}


def test_requires_internal_token(client):
    assert client.get(f"/internal/children/{CHILD}/progress-reviews").status_code == 401


def test_prompt_keeps_specialist_advice_and_omits_parent_note(store):
    row = store.get(done(store, 1))
    row["result"]["seeSpecialist"] = True
    row["result"]["specialistNote"] = "Nên hỏi bác sĩ"
    row["context"]["parentNote"] = " Bé hay ngã "
    text = prompts.review_text([row], "Nhảy")
    assert '"luu_y_chuyen_gia": "Nên hỏi bác sĩ"' in text
    assert "Bé hay ngã" not in text


def kdst_done(store, day, level="steady", version=templates.VERSION, reason=""):
    insight_id = done(store, day, jumps=3, activity="g0-b02")
    row = store.rows[insight_id]
    row["context"]["activity"].update(kdstItem="B02", title="Nhảy lò cò 2–3 bước")
    row.update(
        created_at=dt.datetime(2026, 11, day, 18, tzinfo=dt.timezone.utc),
        prompt_version=version,
        kdst_assessment=scorer.KdstAssessment("kdst_test", "B02", level=level, reason=reason).to_json(),
    )
    row["result"].update(
        observations=["Bé chưa có kỹ năng nhảy lò cò."],
        comment="Bé quá tuổi của bài.",
        watchSigns=["Đa số bé đã làm được."],
        seeSpecialist=True,
        specialistNote="Chờ tập thêm 2–4 tuần rồi hỏi bác sĩ.",
    )
    return insight_id


def test_kdst_only_review_formats_each_label_without_llm(client, store, writer, review_store, monkeypatch):
    old = kdst_done(store, 1, "steady", version="kdst-template-4")
    middle = kdst_done(store, 8, "unsteady")
    latest = kdst_done(store, 15, "not_yet")
    store.rows[latest]["context"]["parentNote"] = "Ba mẹ lo lắng vì gần đây bé không còn nhảy như trước."
    before = deepcopy(store.rows)

    monkeypatch.setattr(settings, "cloud_llm_enabled", False)
    response = post(client, [latest, old, middle], consent=False)
    assert response.status_code == 201, response.text
    body = response.json()
    result = body["result"]
    assert result["progress"] == [
        "Video gửi ngày 02/11/2026 · Nhảy lò cò 2–3 bước. AI phân loại mức thực hiện tương đối ổn định trong video.",
        "Video gửi ngày 09/11/2026 · Nhảy lò cò 2–3 bước. AI phân loại mức thực hiện chưa ổn định trong video.",
        "Video gửi ngày 16/11/2026 · Nhảy lò cò 2–3 bước. AI chưa ghi nhận bé thực hiện được hoạt động trong video.",
    ]
    assert result["behaviorChanges"] == []
    assert not result["seeSpecialist"] and result["specialistNote"] == ""
    assert templates.GENERAL_ADVICE in result["summary"] and "2–4 tuần" not in response.text
    assert len(body["metrics"][0]["points"]) == 3
    [saved] = review_store.rows.values()
    assert saved["prompt_version"] == prompts.PROMPT_VERSION == "progress-review-v6"
    assert saved["llm_model"] is None and writer.calls == []
    assert store.rows == before


def test_mixed_review_excludes_rejected_kdst_fallback_and_keeps_other_warnings(client, store, writer, review_store):
    accepted = kdst_done(store, 1)
    legacy = kdst_done(store, 2, version="video-insight-v2", reason=scorer.OTHER_ITEM)
    other = done(store, 1, activity="g2-3", group="language", jumps=5)
    store.rows[legacy]["result"]["comment"] = "Phản hồi sai bài cần loại bỏ."
    store.rows[other]["result"].update(seeSpecialist=True, specialistNote="Nên hỏi bác sĩ")
    before = deepcopy(store.rows)

    response = post(client, [accepted, legacy, other])
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body["insightIds"]) == {str(accepted), str(other)}
    assert body["result"]["progress"][0].startswith("Video gửi ngày")
    assert body["result"]["progress"][1:] == RESULT.progress
    assert templates.GENERAL_ADVICE in body["result"]["summary"]
    [prompt] = writer.calls
    [session] = json.loads(prompt.split("\n", 1)[1].rsplit("\n", 1)[0])["cac_lan_quay"]
    assert session["luu_y_chuyen_gia"] == "Nên hỏi bác sĩ"
    assert "Nhảy lò cò" not in prompt and "Phản hồi sai bài" not in prompt
    assert all(str(legacy) != p["insightId"] for trend in body["metrics"] for p in trend["points"])
    assert post(client, [accepted, other]).json()["id"] == body["id"]
    assert len(review_store.rows) == len(writer.calls) == 1
    assert store.rows == before


@pytest.mark.parametrize("reason", [scorer.NO_BODY, scorer.OTHER_ITEM, scorer.LOW_CONFIDENCE, None])
def test_review_needs_two_usable_videos_after_excluding_old_fallback(client, store, writer, reason):
    accepted = kdst_done(store, 1)
    legacy = kdst_done(store, 2, version="video-insight-v2", reason=reason)
    if reason is None:
        store.rows[legacy]["kdst_assessment"] = None
    response = post(client, [accepted, legacy])
    assert response.status_code == 422 and "đủ căn cứ" in response.json()["detail"]
    assert writer.calls == []


def test_output_schema_requires_every_result_field():
    fields = set(ReviewResult.model_fields) - {"activities"}
    assert set(prompts.OUTPUT_SCHEMA["required"]) == fields
    assert set(prompts.OUTPUT_SCHEMA["properties"]) == fields


@pytest.mark.parametrize("count,expected_status", [(59, 201), (60, 201), (61, 422)])
def test_insight_count_boundaries_59_60_61(client, store, count, expected_status):
    ids = [done(store, i + 1, jumps=i + 1) for i in range(count)]
    response = post(client, ids)
    assert response.status_code == expected_status, response.text
