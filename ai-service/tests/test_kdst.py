import dataclasses
from pathlib import Path

import numpy as np
import pytest

from app.insights import service
from app.kdst import scorer, templates
from app.kdst.items import ITEMS
from app.pose.metrics import PoseSeries
from tests.conftest import new_insight, write_video
from tests.test_service import OPTIONS, FakeAnalyzer

MODEL = Path(__file__).resolve().parents[1] / "models" / "kdst" / "kdst_v1.onnx"


def standing_child(frames=40) -> np.ndarray:
    """(T, 33, 3) MediaPipe: bé đứng yên giữa khung, lắc nhẹ."""
    kp = np.zeros((33, 3))
    kp[:, 2] = 0.9
    points = {
        0: (0.50, 0.20), 2: (0.49, 0.18), 5: (0.51, 0.18), 7: (0.47, 0.19), 8: (0.53, 0.19),
        11: (0.45, 0.30), 12: (0.55, 0.30), 13: (0.43, 0.40), 14: (0.57, 0.40),
        15: (0.42, 0.50), 16: (0.58, 0.50), 23: (0.47, 0.52), 24: (0.53, 0.52),
        25: (0.47, 0.68), 26: (0.53, 0.68), 27: (0.47, 0.84), 28: (0.53, 0.84),
        29: (0.46, 0.86), 30: (0.54, 0.86), 31: (0.49, 0.87), 32: (0.51, 0.87),
    }
    for i, xy in points.items():
        kp[i, :2] = xy
    seq = np.repeat(kp[None], frames, axis=0)
    seq[:, :, 0] += 0.01 * np.sin(np.linspace(0, 6, frames))[:, None]
    return seq


# ---------------------------------------------------------------------
# Model ONNX
# ---------------------------------------------------------------------
@pytest.fixture(scope="module")
def kdst():
    if not MODEL.is_file():
        pytest.skip("chưa có models/kdst/kdst_v1.onnx")
    pytest.importorskip("onnxruntime")
    return scorer.KdstScorer(MODEL)


def test_scorer_returns_level_and_item(kdst):
    a = kdst.assess(standing_child(), "B01")
    assert a.model_version == "kdst_v1" and a.item == "B01"
    assert a.level in ("not_yet", "unsteady", "steady")
    assert 0 <= a.confidence <= 1 and 0 <= a.item_confidence <= 1
    assert a.predicted_item in {i.code for i in ITEMS}
    assert a.confident == (a.reason == "")


def test_scorer_no_body(kdst):
    empty = np.full((20, 33, 3), np.nan)
    a = kdst.assess(empty, "A01")
    assert a.reason == scorer.NO_BODY and not a.confident and a.level is None


def test_load_missing_model_returns_none(tmp_path):
    assert scorer.load(str(tmp_path / "none.onnx")) is None


# ---------------------------------------------------------------------
# Nhận xét mẫu
# ---------------------------------------------------------------------
def assessment(level="steady", item="B01", reason=""):
    return scorer.KdstAssessment(model_version="kdst_test", item=item, level=level,
                                 confidence=0.9, predicted_item=item, item_confidence=0.9, reason=reason)


ITEM_MOVEMENTS = {
    "A01": "bước lên cầu thang",
    "A02": "bước xuống cầu thang",
    "A03": "ném bóng qua đầu",
    "A04": "đứng một chân",
    "B01": "giữ tư thế đứng một chân",
    "B02": "nhảy lò cò",
    "B03": "bật",
    "B04": "bắt bóng",
    "C01": "chặn bóng bằng chân",
    "C02": "đập bóng",
    "C03": "bật qua dây",
    "C04": "nhảy dây",
}


@pytest.mark.parametrize("item", ITEMS, ids=[i.code for i in ITEMS])
@pytest.mark.parametrize(("level", "meaning"), [
    ("steady", "mức tương đối ổn định"),
    ("unsteady", "mức chưa ổn định"),
    ("not_yet", "chưa ghi nhận bé thực hiện được"),
])
@pytest.mark.parametrize("age_group", ["below", "within", "above"])
def test_template_for_every_item_level_and_age(item, level, meaning, age_group):
    ages = {
        "below": item.age_from_months - 1,
        "within": (item.age_from_months + item.age_to_months) // 2,
        "above": item.age_to_months + 1,
    }
    age = ages[age_group]
    assert 0 <= age <= 120  # Phạm vi của InsightContext trong kiểm thử đơn vị.
    sample = assessment(level, item.code)
    result = templates.render(sample, child_age_months=age)
    assert result == templates.render(sample, child_age_months=ages["within"])
    assert result.can_assess and not result.video_issue
    assert not result.see_specialist and result.specialist_note == ""

    [observation] = result.observations
    assert ITEM_MOVEMENTS[item.code] in observation
    assert all(term in observation for term in ("AI", "trong video này", meaning))
    assert f"“{item.name_vi}”" in result.comment
    assert meaning in result.comment
    assert templates.DISCLAIMER in result.comment and templates.GENERAL_ADVICE in result.comment
    assert bool(result.positives) == (level != "not_yet")
    assert bool(result.watch_signs) == (level != "steady")
    if level == "not_yet":
        assert "không có nghĩa là bé chưa có kỹ năng đó" in result.comment

    optional, suggestion, safety = result.next_steps
    item_text = templates.TEXTS[item.code]
    assert "Nếu bé hứng thú và sẵn sàng" in optional
    assert suggestion == (item_text.challenge if level == "steady" else item_text.practice)
    assert safety == templates.SAFETY_NOTE
    assert "ở gần" in safety and "mặt sàn an toàn" in safety and "không muốn tiếp tục" in safety

    # Tách tên bài chính thức, vốn có số giây hoặc bước ở một số bài.
    prose = " ".join([observation, result.comment.replace(item.name_vi, ""),
                      *result.positives, *result.watch_signs, *result.next_steps]).lower()
    assert not any(char.isdigit() for char in prose)
    assert not any(phrase in prose for phrase in ("đa số", "đừng lo", "bình thường", "sau vài tuần"))


def unsure(item="A01", reason=scorer.OTHER_ITEM, predicted="B02"):
    return scorer.KdstAssessment(model_version="kdst_test", item=item, level="unsteady", confidence=0.7,
                                 predicted_item=predicted, item_confidence=0.4, reason=reason)


@pytest.mark.parametrize(("reason", "primary"), [
    (scorer.NO_BODY, "Hệ thống chưa trích xuất đủ dữ liệu khung xương"),
    (scorer.OTHER_ITEM, "Mẫu chuyển động AI nhận diện chưa phù hợp với bài đã chọn"),
    (scorer.LOW_CONFIDENCE, "AI chưa đủ căn cứ để đưa ra nhận xét đáng tin cậy"),
])
@pytest.mark.parametrize("with_evidence", [False, True])
def test_uncertain_preserves_primary_reason(reason, primary, with_evidence):
    sample = unsure(reason=reason)
    pose = None
    seconds = None
    if with_evidence:
        kp = standing_child()
        kp[-12:] = np.nan  # visibility thấp, hông gần như đứng yên.
        pose = PoseSeries(t=np.arange(40) / 10, kp=kp)
        seconds = 4

    result = templates.uncertain(sample, seconds=seconds, pose=pose)
    assert not result.can_assess and not result.see_specialist and result.specialist_note == ""
    assert result.observations == result.positives == result.watch_signs == []
    assert result.comment == ""
    assert "Đi lên cầu thang" in result.video_issue
    reasons = [line for line in result.video_issue.splitlines() if line.startswith("• ")]
    assert reasons[0].startswith(f"• {primary}")
    assert len(reasons) == (3 if with_evidence else 1)
    assert templates.DISCLAIMER in result.video_issue and templates.GENERAL_ADVICE in result.video_issue
    assert result.next_steps[-1] == templates.SAFETY_NOTE
    assert "Nếu bé sẵn sàng" in result.next_steps[0]


@pytest.mark.parametrize(("item", "predicted"), [("A01", "A02"), ("A02", "A01")])
def test_stairs_mismatch_describes_uncertainty_in_both_directions(item, predicted):
    reasons = templates.diagnose(unsure(item=item, predicted=predicted), hip_shift=0.3)
    assert "chưa phân biệt chắc chắn hướng di chuyển" in reasons[0]
    assert "độ dịch chuyển trong khung hình thấp" in reasons[1]
    assert not any("quá cao" in reason or "máy quay đi theo bé" in reason for reason in reasons)


def test_diagnose_describes_auxiliary_metrics_without_claiming_the_cause():
    sample = unsure(reason=scorer.LOW_CONFIDENCE, predicted="A01")
    low_visibility = templates.diagnose(sample, seconds=3.3, visible_ratio=0.74, hip_shift=0.3)
    low_shift = templates.diagnose(sample, seconds=3.3, visible_ratio=0.99, hip_shift=0.3)
    assert "chưa đủ căn cứ" in low_visibility[0] == low_shift[0]
    assert "có thể chưa ghi lại đầy đủ" in low_visibility[1] == low_shift[1]
    assert "chưa nhận diện rõ khung xương trong một phần video" in low_visibility[2]
    assert "độ dịch chuyển trong khung hình thấp" in low_shift[2]
    assert len(low_visibility) == len(low_shift) == templates.MAX_REASONS


@pytest.mark.parametrize("level", [None, "invalid", "not_yet"])
def test_direct_render_without_accepted_label_remains_uncertain(level):
    sample = assessment(level, reason=scorer.NO_BODY if level == "not_yet" else "")
    assert templates.render(sample, 45) == templates.uncertain(sample)


def test_uncertain_handles_empty_pose():
    pose = PoseSeries(t=np.array([]), kp=np.empty((0, 33, 3)))
    sample = unsure(predicted=None)
    assert templates.uncertain(sample, pose=pose) == templates.uncertain(sample)


@pytest.mark.parametrize("item", [i.code for i in ITEMS])
def test_every_filming_guide_is_optional_and_safe(item):
    optional, framing, placement, safety = templates.filming_guide(item)
    assert "Nếu bé sẵn sàng" in optional and "ở gần để hỗ trợ" in optional
    assert "toàn thân" in framing
    assert "Nếu thuận tiện" in placement and "tránh cản lối đi" in placement
    assert safety == templates.SAFETY_NOTE



# ---------------------------------------------------------------------
# Luồng xử lý job
# ---------------------------------------------------------------------
class FakeScorer:
    version = "kdst_test"

    def __init__(self, result):
        self.result = result
        self.calls = []

    def unusable(self, item, reason):
        return scorer.KdstAssessment(model_version=self.version, item=item, reason=reason)

    def assess(self, keypoints, item):
        self.calls.append(item)
        return dataclasses.replace(self.result, item=item)


@pytest.fixture
def kdst_options(tmp_path, monkeypatch):
    """Pose model 'có sẵn' + extract_pose trả bé đứng yên (không chạy MediaPipe thật)."""
    pose_model = tmp_path / "pose.task"
    pose_model.write_bytes(b"x")
    from app.pose import landmarks

    monkeypatch.setattr(
        landmarks, "extract_pose",
        lambda *a: PoseSeries(t=np.arange(40) / 10, kp=standing_child()),
    )

    def make(result):
        return dataclasses.replace(
            OPTIONS,
            pose_models=dataclasses.replace(OPTIONS.pose_models, pose_model_path=str(pose_model)),
            kdst=FakeScorer(result),
        )

    return make


def queue(store, tmp_path, **kwargs):
    path = write_video(tmp_path / "v.mp4", seconds=4)
    service.submit(new_insight(**kwargs), str(path), store)
    return store.claim_next(), path


def test_confident_model_skips_llm(store, tmp_path, kdst_options):
    job, path = queue(store, tmp_path, kdst_item="B01", metrics=["standing_seconds"])
    options = kdst_options(assessment("unsteady"))
    analyzer = FakeAnalyzer()
    service.process(job, store, analyzer, options)

    row = store.get(job["id"])
    assert row["status"] == "done" and analyzer.calls == []
    assert row["result"]["canAssess"] and "Đứng một chân" in row["result"]["comment"]
    assert row["llm_model"] == "kdst_test" and row["prompt_version"] == templates.VERSION == "kdst-template-6"
    assert row["kdst_assessment"]["level"] == "unsteady"
    assert row["evidence"]["metrics"][0]["key"] == "standing_seconds"  # dùng lại khung xương
    assert not Path(path).exists()


@pytest.mark.parametrize("reason", [scorer.NO_BODY, scorer.OTHER_ITEM, scorer.LOW_CONFIDENCE])
def test_unsure_kdst_cannot_reach_llm_even_with_old_fallback_env(
    store, tmp_path, kdst_options, monkeypatch, reason,
):
    monkeypatch.setenv("KDST_LLM_FALLBACK", "true")
    job, _ = queue(store, tmp_path, kdst_item="B01", metrics=[])
    options = kdst_options(assessment(level="not_yet", reason=reason))
    analyzer = FakeAnalyzer()
    service.process(job, store, analyzer, options)

    row = store.get(job["id"])
    assert row["status"] == "done" and analyzer.calls == []
    assert not row["result"]["canAssess"] and row["result"]["videoIssue"]
    assert templates.GENERAL_ADVICE in row["result"]["videoIssue"]
    assert row["result"]["observations"] == row["result"]["positives"] == []
    assert row["prompt_version"] == templates.VERSION
    assert row["kdst_assessment"]["reason"] == reason


@pytest.mark.parametrize("failure", ["no_scorer", "no_pose_model", "pose_error", "scorer_error"])
def test_unavailable_kdst_explains_system_issue_without_using_llm(
    store, tmp_path, kdst_options, monkeypatch, failure,
):
    job, _ = queue(store, tmp_path, kdst_item="B01", metrics=[])
    options = kdst_options(assessment())

    def fail(*args):
        raise RuntimeError("synthetic failure")

    if failure == "no_scorer":
        options = dataclasses.replace(options, kdst=None)
    elif failure == "no_pose_model":
        options = dataclasses.replace(
            options, pose_models=dataclasses.replace(options.pose_models, pose_model_path="missing.task")
        )
    elif failure == "pose_error":
        from app.pose import landmarks

        monkeypatch.setattr(landmarks, "extract_pose", fail)
    else:
        monkeypatch.setattr(options.kdst, "assess", fail)

    analyzer = FakeAnalyzer()
    service.process(job, store, analyzer, options)
    row = store.get(job["id"])
    assert row["status"] == "done" and analyzer.calls == []
    assert row["result"] == templates.unavailable("B01").model_dump(by_alias=True)
    assert row["llm_model"] is None and row["kdst_assessment"] is None


def test_activity_without_kdst_item_uses_llm(store, tmp_path, kdst_options):
    job, _ = queue(store, tmp_path, metrics=[])
    options = kdst_options(assessment())
    analyzer = FakeAnalyzer()
    service.process(job, store, analyzer, options)
    assert len(analyzer.calls) == 1 and options.kdst.calls == []
    assert store.get(job["id"])["kdst_assessment"] is None
