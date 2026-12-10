from typing import Literal
from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from app.core.database import get_db
from app.features.auth.dependencies import current_user_id, token_identity
from app.core.config import settings
from app.shared.access import require_child_access
from . import repository, service

router = APIRouter(prefix='/api/v1/notifications', tags=['mobile: notifications'])


def get_notification_repository():
    return repository


class ReadBody(BaseModel):
    ids: list[UUID] = Field(default_factory=list, max_length=200)
    all: bool = False

class Preferences(BaseModel):
    push_enabled: bool = True
    timezone_offset: int = Field(default=420, ge=-720, le=840)
    send_hour: int = Field(default=8, ge=0, le=23)
    send_minute: int = Field(default=0, ge=0, le=59)
    growth_interval_days: int = Field(default=30, ge=7, le=365)

class Device(BaseModel):
    token: str = Field(min_length=20, max_length=4096)
    platform: Literal['android','ios']

class GrowthSetting(BaseModel):
    enabled: bool = True
    snoozed_until: date | None = None
    mode: Literal['age_based', 'custom'] = 'age_based'
    interval_days: Literal[15, 30, 60, 90, 180] | None = None


class GrowthSchedule(BaseModel):
    model_config = ConfigDict(extra='forbid')

    enabled: bool
    mode: Literal['age_based', 'custom']
    interval_days: Literal[15, 30, 60, 90, 180] | None


class GrowthSchedules(BaseModel):
    model_config = ConfigDict(extra='forbid')

    weight: GrowthSchedule
    height: GrowthSchedule
    head_circumference: GrowthSchedule

@router.get('')
def listing(offset: int = Query(0,ge=0), limit: int = Query(50,ge=1,le=100), user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_notification_repository)):
    with conn:
        service.generate(conn,user,repo=repo)
        return service.inbox(conn,user,offset,limit,repo=repo)

@router.post('/read')
def read(body: ReadBody, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_notification_repository)):
    service.mark_read(conn,user,body.ids,body.all,repo=repo)
    return {'ok':True}

@router.get('/preferences')
def preferences(user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_notification_repository)):
    return service.preferences(conn,user,repo=repo) or Preferences().model_dump()

@router.put('/preferences')
def save_preferences(body: Preferences,user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_notification_repository)):
    service.save_preferences(conn,user,body.model_dump(),repo=repo)
    return body

@router.get('/growth/{child_id}')
def growth_settings_all(child_id: UUID, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_notification_repository)):
    """Lấy cài đặt nhắc cho cả 3 chỉ số của một trẻ, kèm chu kỳ mặc định theo tuổi."""
    require_child_access(conn, child_id, user, 'growth', 'view')
    return service.growth_settings(conn,child_id,user,repo=repo)


@router.put('/growth/{child_id}/{metric}')
def growth_setting(child_id: UUID, metric: Literal['weight','height','head_circumference'], body: GrowthSetting, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_notification_repository)):
    require_child_access(conn, child_id, user, 'growth', 'edit')
    service.save_growth_settings(
        conn, child_id, user, {metric: body.model_dump(exclude_unset=True)}, repo=repo,
    )
    return {'ok': True}


@router.put('/growth/{child_id}')
def save_growth_settings(child_id: UUID, body: GrowthSchedules, user=Depends(current_user_id), conn=Depends(get_db), repo=Depends(get_notification_repository)):
    require_child_access(conn, child_id, user, 'growth', 'edit')
    service.save_growth_settings(conn, child_id, user, body.model_dump(), repo=repo)
    return {'ok': True}

@router.put('/device')
def device(body: Device,request: Request,user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_notification_repository)):
    _,sid=token_identity(request,settings.auth_audience)
    service.register_device(conn,user,sid,body.token,body.platform,repo=repo)
    return {'ok':True}

@router.delete('/device')
def remove_device(body: Device,user=Depends(current_user_id),conn=Depends(get_db),repo=Depends(get_notification_repository)):
    service.remove_device(conn,user,body.token,repo=repo)
    return {'ok':True}
