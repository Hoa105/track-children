"""API nội bộ cho đánh giá tổng hợp — chỉ backend gọi (X-Internal-Token)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from psycopg.errors import CheckViolation

from app.insights.repository import InsightStore
from app.insights.router import get_store, require_internal
from app.llm.client import TextGenerator
from app.reviews import service
from app.reviews.repository import ReviewStore
from app.schemas.review import NewReview, Review


def get_review_store(request: Request) -> ReviewStore:
    return request.app.state.review_store


def get_writer(request: Request) -> TextGenerator:
    return request.app.state.review_writer


router = APIRouter(prefix="/internal", tags=["internal: progress reviews"],
                   dependencies=[Depends(require_internal)])


@router.post("/progress-reviews", response_model=Review, status_code=status.HTTP_201_CREATED)
def create_review(
    new: NewReview,
    insights: InsightStore = Depends(get_store),
    reviews: ReviewStore = Depends(get_review_store),
    writer: TextGenerator = Depends(get_writer),
):
    """Gom các nhận xét video đã xong → nhận xét tổng hợp. Cùng tập video thì trả lại kết quả cũ."""
    try:
        row = service.create_review(new, insights, reviews, writer)
    except service.ReviewError as e:
        raise HTTPException(e.status_code, e.message) from None
    except CheckViolation as error:
        if error.diag.constraint_name == "ai_child_deleted":
            raise HTTPException(404, "Không tìm thấy hồ sơ trẻ") from None
        raise
    return service.to_review(row)


@router.get("/children/{child_id}/progress-reviews", response_model=list[Review])
def list_reviews(child_id: UUID, activity_ref: str | None = None,
                 reviews: ReviewStore = Depends(get_review_store)):
    return service.list_reviews(reviews, child_id, activity_ref)


@router.get("/children/{child_id}/progress-reviews/{review_id}", response_model=Review)
def get_review(child_id: UUID, review_id: UUID, reviews: ReviewStore = Depends(get_review_store)):
    try:
        return service.get_review(reviews, child_id, review_id)
    except service.ReviewError as error:
        raise HTTPException(error.status_code, error.message) from None
