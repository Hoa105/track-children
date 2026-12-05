from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.routing import APIRoute

from app.core.database import get_db
from app.features.auth.dependencies import current_user_id
from app.shared.access import require_child_access

from . import repository, service
from .schemas import CompleteBody, SaveBody, StartBody
from .service import AssessmentError, AssessmentErrorKind


_ERROR_STATUS = {
    AssessmentErrorKind.NOT_FOUND: 404,
    AssessmentErrorKind.CONFLICT: 409,
    AssessmentErrorKind.UNAVAILABLE: 503,
    AssessmentErrorKind.INVALID: 422,
}


class AssessmentRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def translate_error(request):
            try:
                return await handle(request)
            except AssessmentError as error:
                raise HTTPException(_ERROR_STATUS[error.kind], str(error)) from error

        return translate_error


def get_assessment_repository():
    return repository


router = APIRouter(
    prefix="/api/v1/children/{child_id}/assessment",
    tags=["mobile: assessment"],
    route_class=AssessmentRoute,
)


TimezoneOffset = Annotated[int, Query(ge=-720, le=840)]


def access(conn, child, user, edit=False):
    level = "edit" if edit else "view"
    return require_child_access(conn, child, user, "assessment", level)


@router.get("/overview")
def overview(child_id: UUID, tz: TimezoneOffset = 420, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user)
    return service.overview(conn, child, tz, repo=repo)


@router.get("/assessments")
def history(child_id: UUID, age: int | None = None, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50), user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user)
    return service.history(conn, child, age, offset, limit, repo=repo)


@router.post("/assessments")
def start(child_id: UUID, body: StartBody, tz: TimezoneOffset = 420, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user, edit=True)
    return service.start(conn, child, user, body.id, body.chronological_guidance_confirmed, tz, repo=repo)


@router.get("/assessments/{attempt_id}")
def load(child_id: UUID, attempt_id: UUID, tz: TimezoneOffset = 420, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user)
    return service.load(conn, child, attempt_id, tz, repo=repo)


@router.patch("/assessments/{attempt_id}")
def save(child_id: UUID, attempt_id: UUID, body: SaveBody, tz: TimezoneOffset = 420, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user, edit=True)
    return service.save(conn, child, attempt_id, body, tz, repo=repo)


@router.post("/assessments/{attempt_id}/complete")
def complete(child_id: UUID, attempt_id: UUID, body: CompleteBody, tz: TimezoneOffset = 420, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_assessment_repository),
):
    child = access(conn, child_id, user, edit=True)
    return service.complete(conn, child, attempt_id, body.expected_version, tz, repo=repo)
