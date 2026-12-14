"""Xử lý một job: kiểm tra video → (vận động) đo MediaPipe → nhận xét → lưu kết quả.

Hoạt động K-DST dùng kết quả chấm của scorer hoặc trả trạng thái chưa nhận xét được.
Các hoạt động khác dùng LLM.

Video luôn bị xóa khi job kết thúc (done / rejected / failed); chỉ giữ lại khi
còn chờ thử lại.
"""

import datetime as dt
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

from app.insights.entities import (
    DiaryVideoInsight, InsightCompletion, InsightFailure, InsightRejection,
    InsightRetry, InsightsForChild, InsightVideoRemoval,
)
from app.kdst import scorer as kdst_scorer
from app.kdst import templates as kdst_templates
from app.llm.client import LLMError, TransientLLMError, VideoAnalyzer
from app.insights.repository import InsightStore
from app.pose import evidence as pose_evidence
from app.pose import metrics as pose_metrics
from app.schemas.insight import MOTOR_GROUPS, Evidence, Insight, InsightContext, NewInsight
from app.video import frames as video_frames
from app.video import quality

log = logging.getLogger(__name__)

FAILED_MESSAGE = "Chưa phân tích được video lúc này. Ba mẹ thử gửi lại sau ít phút nhé."
CLOUD_DISABLED = "Phân tích qua dịch vụ AI bên ngoài đang tạm tắt."


@dataclass(frozen=True)
class ProcessOptions:
    max_frames: int
    frame_max_side: int
    min_seconds: float
    max_seconds: float
    max_attempts: int
    pose_enabled: bool
    pose_models: pose_evidence.PoseModels
    kdst: kdst_scorer.KdstScorer | None = None
    cloud_llm_enabled: bool = False


def retry_delay(attempt: int) -> dt.timedelta:
    return dt.timedelta(seconds=30 * 2 ** (attempt - 1))  # 30 s, 60 s, 120 s…


def submit(new: NewInsight, video_path: str, store: InsightStore) -> dict:
    return store.create(DiaryVideoInsight(
        child_id=new.child_id,
        requested_by=new.requested_by,
        activity_ref=new.context.activity.id,
        activity_group=new.context.activity.group,
        context=new.context.model_dump(mode="json", by_alias=True),
        consented_at=new.consented_at,
        video_path=video_path,
    ))


def remove_deleted_videos(target: InsightsForChild, paths: list[str], store: InsightStore) -> None:
    for path in paths:
        _remove(path)
        video_frames.transcoded_path(path).unlink(missing_ok=True)
        store.acknowledge_deleted_video(target, path)


def sweep_orphan_videos(directory: Path, store: InsightStore, min_age: dt.timedelta) -> None:
    for row in store.finished_video_paths():
        try:
            _remove(row["video_path"])
            video_frames.transcoded_path(row["video_path"]).unlink(missing_ok=True)
            store.clear_video(InsightVideoRemoval(row["id"]))
        except OSError as error:
            log.warning("Could not remove finished video (%s)", type(error).__name__)
    if not directory.is_dir():
        return
    cutoff = time.time() - min_age.total_seconds()
    referenced = set()
    for value in store.referenced_video_paths():
        referenced.update((Path(value).resolve(), video_frames.transcoded_path(value).resolve()))
    for path in directory.iterdir():
        if not re.fullmatch(r"[0-9a-f-]{36}(?:\.h264)?\.(?:mp4|mov|m4v|3gp|webm|mkv)", path.name):
            continue
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_mtime < cutoff and path.resolve() not in referenced:
                path.unlink(missing_ok=True)
        except FileNotFoundError:
            continue


def _remove(path: str | None) -> None:
    if path:
        Path(path).unlink(missing_ok=True)


def measure_evidence(path, info, context: InsightContext, options: ProcessOptions,
                     pose: pose_metrics.PoseSeries | None = None) -> Evidence | None:
    if not options.pose_enabled or context.activity.group not in MOTOR_GROUPS:
        return None
    return pose_evidence.measure(path, info, context.metrics, options.pose_models, pose)


def assess_kdst(path, info, context: InsightContext, options: ProcessOptions):
    """(khung xương, kết quả chấm) cho hoạt động K-DST; (None, None) khi không chấm bằng model."""
    item = context.activity.kdst_item
    if not item or options.kdst is None or not options.pose_enabled:
        return None, None
    model_path = options.pose_models.pose_model_path
    if not Path(model_path).is_file():
        return None, None
    pose = None
    try:
        from app.pose import landmarks

        pose = landmarks.extract_pose(path, info, model_path, options.pose_models.sample_fps)
        if pose_metrics.detection_ratio(pose) < pose_evidence.MIN_POSE_DETECTION:
            return pose, options.kdst.unusable(item, kdst_scorer.NO_BODY)
        return pose, options.kdst.assess(pose.kp, item)
    except Exception:  # noqa: BLE001 — báo bộ phân tích vận động chưa xử lý được video
        log.exception("K-DST analysis failed for %s", path)
        return pose, None


def read_video(path: str, options: ProcessOptions) -> tuple[str, video_frames.VideoInfo, list]:
    """(đường dẫn đọc được, thông tin, khung hình). OpenCV không giải mã được
    (vd. AV1) thì chuyển sang H.264 bằng ffmpeg rồi đọc lại."""
    try:
        info = video_frames.probe(path)
        frames = video_frames.sample(path, info, options.max_frames, options.frame_max_side)
        if frames:
            return path, info, frames
    except video_frames.UnreadableVideo:
        pass
    converted = video_frames.transcode(path)
    if converted is None:
        raise video_frames.UnreadableVideo("Máy chủ chưa đọc được định dạng video này")
    try:
        info = video_frames.probe(converted)
        frames = video_frames.sample(converted, info, options.max_frames, options.frame_max_side)
    except video_frames.UnreadableVideo:
        _remove(converted)
        raise
    return converted, info, frames


def process(job: dict, store: InsightStore, analyzer: VideoAnalyzer, options: ProcessOptions) -> None:
    insight_id, path = job["id"], job["video_path"]
    finished = True
    converted = None
    try:
        if store.get(insight_id) is None:
            return
        if not path or not Path(path).is_file():
            store.fail(InsightFailure(insight_id, "video file missing", FAILED_MESSAGE))
            return
        context = InsightContext.model_validate(job["context"])
        if not context.activity.kdst_item and not options.cloud_llm_enabled:
            store.fail(InsightFailure(insight_id, "cloud_disabled", CLOUD_DISABLED))
            return
        try:
            readable, info, frames = read_video(path, options)
        except video_frames.UnreadableVideo as e:
            store.reject(InsightRejection(insight_id, f"{e}. Ba mẹ thử quay lại hoặc chọn video khác nhé.", None))
            return
        if readable != path:
            converted = readable

        report = quality.assess(info, frames, options.min_seconds, options.max_seconds)
        if report.reject_reason:
            store.reject(InsightRejection(insight_id, report.reject_reason, round(info.seconds, 1)))
            return

        pose, assessment = assess_kdst(readable, info, context, options)
        evidence = measure_evidence(readable, info, context, options, pose)
        if item := context.activity.kdst_item:
            if assessment is None:
                result = kdst_templates.unavailable(item)
            elif assessment.confident:
                result = kdst_templates.render(assessment, context.child_age_months)
            else:
                result = kdst_templates.uncertain(assessment, seconds=info.seconds, pose=pose)
            store.complete(InsightCompletion(
                insight_id,
                result=result.model_dump(mode="json", by_alias=True),
                evidence=evidence.model_dump(mode="json", by_alias=True) if evidence else None,
                video_seconds=round(info.seconds, 1),
                llm_model=assessment.model_version if assessment else None,
                prompt_version=kdst_templates.VERSION,
                usage={},
                kdst_assessment=assessment.to_json() if assessment else None,
            ))
            return

        try:
            if store.get(insight_id) is None:
                return
            analysis = analyzer.analyze(context, frames, info.seconds, report.notes, evidence)
        except TransientLLMError:
            if job["attempts"] < options.max_attempts:
                finished = False
                store.retry_later(InsightRetry(
                    insight_id, "cloud_transient_error", dt.datetime.now(dt.timezone.utc) + retry_delay(job["attempts"])
                ))
            else:
                store.fail(InsightFailure(insight_id, "cloud_transient_error", FAILED_MESSAGE))
            return
        except LLMError:
            store.fail(InsightFailure(insight_id, "cloud_request_error", FAILED_MESSAGE))
            return

        store.complete(InsightCompletion(
            insight_id,
            result=analysis.result.model_dump(mode="json", by_alias=True),
            evidence=evidence.model_dump(mode="json", by_alias=True) if evidence else None,
            video_seconds=round(info.seconds, 1),
            llm_model=analysis.model,
            prompt_version=analysis.prompt_version,
            usage=analysis.usage,
        ))
    except Exception as e:  # noqa: BLE001 — lỗi không lường trước: đánh dấu failed, không treo job
        log.warning("Video insight %s failed (%s)", insight_id, type(e).__name__)
        store.fail(InsightFailure(insight_id, "video_processing_error", FAILED_MESSAGE))
    finally:
        _remove(converted)  # bản chuyển mã chỉ dùng trong lần xử lý này
        if finished:
            _remove(path)
            store.clear_video(InsightVideoRemoval(insight_id))


def to_insight(row: dict) -> Insight:
    return Insight(
        id=row["id"],
        child_id=row["child_id"],
        activity_ref=row["activity_ref"],
        status=row["status"],
        message=row["message"],
        result=row["result"],
        evidence=row["evidence"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
    )
