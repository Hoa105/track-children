from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.routing import APIRoute
from pydantic import BaseModel,Field
from app.core.database import get_db
from app.features.auth.dependencies import current_user_id
from app.shared.access import require_child_access
from . import repository, service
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


router=APIRouter(prefix='/api/v1/children/{child_id}/assessment',tags=['mobile: assessment'],route_class=AssessmentRoute)
class StartBody(BaseModel):
    id:UUID
    chronological_guidance_confirmed:bool=False
class SaveBody(BaseModel):
    expected_version:int=Field(ge=1)
    answers:dict[str,Literal['achieved','not_yet','not_observed']]
    regression:Literal['yes','no','unsure']|None=None
    caregiver_concern:Literal['yes','no']|None=None
class CompleteBody(BaseModel):
    expected_version:int=Field(ge=1)

def access(conn,child,user,edit=False):return require_child_access(conn,child,user,'assessment','edit' if edit else 'view')

@router.get('/overview')
def overview(child_id:UUID,tz:int=Query(420,ge=-720,le=840),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.overview(conn,access(conn,child_id,user),tz,repo=repo)
@router.get('/assessments')
def history(child_id:UUID,age:int|None=None,offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=50),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.history(conn,access(conn,child_id,user),age,offset,limit,repo=repo)
@router.post('/assessments')
def start(child_id:UUID,body:StartBody,tz:int=Query(420,ge=-720,le=840),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.start(conn,access(conn,child_id,user,True),user,body.id,body.chronological_guidance_confirmed,tz,repo=repo)
@router.get('/assessments/{attempt_id}')
def load(child_id:UUID,attempt_id:UUID,tz:int=Query(420,ge=-720,le=840),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.load(conn,access(conn,child_id,user),attempt_id,tz,repo=repo)
@router.patch('/assessments/{attempt_id}')
def save(child_id:UUID,attempt_id:UUID,body:SaveBody,tz:int=Query(420,ge=-720,le=840),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.save(conn,access(conn,child_id,user,True),attempt_id,body,tz,repo=repo)
@router.post('/assessments/{attempt_id}/complete')
def complete(child_id:UUID,attempt_id:UUID,body:CompleteBody,tz:int=Query(420,ge=-720,le=840),user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_assessment_repository)):
    return service.complete(conn,access(conn,child_id,user,True),attempt_id,body.expected_version,tz,repo=repo)
