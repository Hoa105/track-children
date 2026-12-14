"""Tổng hợp nhận xét video, phân loại K-DST theo ngày và chuỗi số đo độc lập."""

from datetime import timedelta, timezone
from uuid import UUID

from app.core.config import settings
from app.insights.repository import InsightStore
from app.kdst import templates
from app.llm.client import LLMError, TextGenerator, TransientLLMError
from app.reviews import prompts
from app.reviews.entities import ProgressReview, ReviewsForChild
from app.reviews.repository import ReviewStore
from app.schemas.review import MIN_INSIGHTS, MetricPoint, MetricTrend, NewReview, Review, ReviewResult


ALL_ACTIVITIES = "Tất cả hoạt động"
KDST_PROGRESS_TEXT = {
    "steady": "AI phân loại mức thực hiện tương đối ổn định trong video.",
    "unsteady": "AI phân loại mức thực hiện chưa ổn định trong video.",
    "not_yet": "AI chưa ghi nhận bé thực hiện được hoạt động trong video.",
}
VIETNAM_TIME = timezone(timedelta(hours=7))


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def usable(row: dict) -> bool:
    return row["status"] == "done" and bool((row["result"] or {}).get("canAssess"))


def is_kdst(row: dict) -> bool:
    return bool(
        row["context"]["activity"].get("kdstItem")
        or row.get("kdst_assessment")
        or (row.get("prompt_version") or "").startswith("kdst-template-")
    )


def kdst_progress(row: dict) -> str | None:
    assessment = row.get("kdst_assessment") or {}
    activity = row["context"]["activity"]
    text = KDST_PROGRESS_TEXT.get(assessment.get("level"))
    if (
        not text
        or assessment.get("reason")
        or (activity.get("kdstItem") and activity["kdstItem"] != assessment.get("item"))
    ):
        return None
    received_date = row["created_at"].astimezone(VIETNAM_TIME).strftime("%d/%m/%Y")
    return f"Video gửi ngày {received_date} · {activity['title']}. {text}"


def metric_trends(rows: list[dict]) -> list[MetricTrend]:
    """Số đo tự động theo thời gian, mỗi (hoạt động, khóa số đo) một chuỗi — không trộn
    số lần nhảy của hai hoạt động khác nhau. rows đã sắp theo thời gian."""
    many = len({r["activity_ref"] for r in rows}) > 1
    trends: dict[tuple[str, str], MetricTrend] = {}
    for row in rows:
        evidence = row.get("evidence") or {}
        if not evidence.get("available"):
            continue
        ref, title = row["activity_ref"], row["context"]["activity"]["title"]
        for m in evidence.get("metrics", []):
            trend = trends.setdefault((ref, m["key"]), MetricTrend(
                key=f"{ref}:{m['key']}" if many else m["key"],
                label=f"{m['label']} – {title}" if many else m["label"],
                unit=m["unit"],
                points=[],
            ))
            trend.points.append(MetricPoint(insight_id=row["id"], at=row["created_at"], value=m["value"]))
    for trend in trends.values():
        if len(trend.points) > 1:
            trend.change = round(trend.points[-1].value - trend.points[0].value, 2)
    return list(trends.values())


def create_review(new: NewReview, insights: InsightStore, reviews: ReviewStore,
                  writer: TextGenerator) -> dict:
    ids = sorted(set(new.insight_ids))
    if len(ids) < MIN_INSIGHTS:
        raise ReviewError(422, f"Cần ít nhất {MIN_INSIGHTS} video để đánh giá tổng hợp")
    rows = insights.get_many(ids)
    # Không lộ nhận xét của bé khác dù đoán được id
    if len(rows) != len(ids) or any(r["child_id"] != new.child_id for r in rows):
        raise ReviewError(404, "Không tìm thấy video đã phân tích")
    if not all(usable(r) for r in rows):
        raise ReviewError(422, "Chỉ đánh giá được những video AI đã nhận xét xong")

    rows.sort(key=lambda r: (r["created_at"], r["id"]))
    included, text_rows, progress = [], [], []
    for row in rows:
        if is_kdst(row):
            line = kdst_progress(row)
            if line is None:
                continue
            progress.append(line)
        else:
            text_rows.append(row)
        included.append(row)
    if len(included) < MIN_INSIGHTS:
        raise ReviewError(422, f"Cần ít nhất {MIN_INSIGHTS} video có kết quả đủ căn cứ để tổng hợp")
    rows = included
    ids = sorted(row["id"] for row in rows)
    groups = {r["activity_group"] for r in rows}

    existing = reviews.find(new.child_id, ids, prompts.PROMPT_VERSION)
    if existing is not None:
        return existing

    refs = {r["activity_ref"] for r in rows}
    latest = rows[-1]["context"]
    if len(refs) == 1:
        title = latest["activity"]["title"]
    elif len(groups) == 1:
        title = f"Nhóm {latest['criteria']['name']}"
    else:
        title = ALL_ACTIVITIES
    model, usage = None, {}
    if text_rows:
        if not settings.cloud_llm_enabled:
            raise ReviewError(503, "Tổng hợp qua dịch vụ AI bên ngoài đang tạm tắt.")
        if new.cloud_consented_at is None:
            raise ReviewError(428, "Cần đồng ý gửi dữ liệu nhật ký tới dịch vụ AI bên ngoài.")
        text_title = "Các hoạt động có nhận xét video" if progress else title
        try:
            analysis = writer.generate_text(
                prompts.SYSTEM_PROMPT, prompts.review_text(text_rows, text_title), prompts.OUTPUT_SCHEMA,
                ReviewResult, prompts.PROMPT_VERSION,
            )
        except TransientLLMError:
            raise ReviewError(503, "AI đang bận, ba mẹ thử lại sau ít phút nhé") from None
        except LLMError:
            raise ReviewError(502, "Chưa tổng hợp được lúc này, ba mẹ thử lại sau nhé") from None
        result = analysis.result
        model = analysis.model
        usage = {**analysis.usage, "cloudConsentedAt": new.cloud_consented_at.isoformat()}
    else:
        result = ReviewResult(summary="Mỗi dòng bên dưới là kết quả AI phân loại một video K-DST.")

    # Danh sách hoạt động lấy từ dữ liệu, không để AI tự đếm.
    updates = {"activities": list(dict.fromkeys(r["context"]["activity"]["title"] for r in rows))}
    if progress:
        updates["progress"] = [*progress, *result.progress]
        updates["summary"] = " ".join((result.summary, templates.DISCLAIMER, templates.GENERAL_ADVICE))
    result = result.model_copy(update=updates)
    return reviews.create(ProgressReview(
        child_id=new.child_id,
        requested_by=new.requested_by,
        activity_ref=refs.pop() if len(refs) == 1 else None,
        activity_group=groups.pop() if len(groups) == 1 else None,
        activity_title=title,
        insight_ids=tuple(ids),
        period_from=rows[0]["created_at"],
        period_to=rows[-1]["created_at"],
        result=result.model_dump(mode="json", by_alias=True),
        metrics=[trend.model_dump(mode="json", by_alias=True) for trend in metric_trends(rows)],
        llm_model=model,
        prompt_version=prompts.PROMPT_VERSION,
        usage=usage,
    ))


def to_review(row: dict) -> Review:
    return Review(
        id=row["id"],
        child_id=row["child_id"],
        activity_ref=row["activity_ref"],
        activity_group=row.get("activity_group"),
        activity_title=row["activity_title"],
        insight_ids=row["insight_ids"],
        period_from=row["period_from"],
        period_to=row["period_to"],
        result=row["result"],
        metrics=row["metrics"],
        created_at=row["created_at"],
    )


def list_reviews(reviews: ReviewStore, child_id: UUID, activity_ref: str | None) -> list[Review]:
    return [to_review(row) for row in reviews.list_for_child(child_id, activity_ref)]


def get_review(reviews: ReviewStore, child_id: UUID, review_id: UUID) -> Review:
    row = reviews.get(review_id)
    if row is None or row["child_id"] != child_id:
        raise ReviewError(404, "Không tìm thấy")
    return to_review(row)


def delete_reviews(reviews: ReviewStore, child_id: UUID) -> None:
    reviews.delete_for_child(ReviewsForChild(child_id))
