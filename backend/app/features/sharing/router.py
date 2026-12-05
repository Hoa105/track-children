"""HTTP endpoints for child sharing."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.routing import APIRoute
from psycopg2.extensions import connection as Connection

from app.core.database import get_db
from app.features.auth.dependencies import current_user_id
from app.features.sharing import repository
from app.features.sharing.errors import SharingError, SharingErrorKind
from app.features.sharing.schemas import InvitationCreate, PermissionUpdate
from app.features.sharing.service import SharingService
from app.shared.change_log_repository import log_change


class SharingRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except SharingError as exc:
                raise HTTPException(
                    {
                        SharingErrorKind.INVALID_REQUEST: status.HTTP_400_BAD_REQUEST,
                        SharingErrorKind.NOT_FOUND: status.HTTP_404_NOT_FOUND,
                        SharingErrorKind.CONFLICT: status.HTTP_409_CONFLICT,
                    }[exc.kind],
                    str(exc),
                ) from exc

        return handle


router = APIRouter(prefix="/api/v1", tags=["mobile: sharing"], route_class=SharingRoute)


def get_sharing_service(conn: Connection = Depends(get_db)) -> SharingService:
    return SharingService(conn, repository, log_change)


@router.get("/children/{child_id}/sharing")
def get_sharing(
    child_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    return service.get_sharing(child_id, user_id)


@router.put("/children/{child_id}/sharing/members/{member_id}")
def update_member_permissions(
    child_id: UUID,
    member_id: UUID,
    body: PermissionUpdate,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    service.update_member_permissions(child_id, member_id, user_id, dict(body.permissions))
    return {"memberId": str(member_id), "permissions": body.permissions}


@router.delete(
    "/children/{child_id}/sharing/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_member(
    child_id: UUID,
    member_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    service.revoke_member(child_id, member_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/children/{child_id}/sharing/invitations", status_code=201)
def create_invitation(
    child_id: UUID,
    body: InvitationCreate,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    invitation = service.create_invitation(
        child_id,
        user_id,
        email=body.email,
        phone=body.phone,
        relationship=body.relationship,
        permissions=dict(body.permissions),
    )
    return {
        "id": invitation.id,
        "status": invitation.status,
        "expires_at": invitation.expires_at,
        "invite_code": invitation.invite_code,
    }


@router.delete(
    "/children/{child_id}/sharing/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def cancel_invitation(
    child_id: UUID,
    invitation_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    service.cancel_invitation(child_id, invitation_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/children/{child_id}/sharing/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_child(
    child_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    service.leave_child(child_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sharing/invitations")
def list_incoming_invitations(
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    """Lời mời đang chờ gửi tới tài khoản hiện tại (theo tài khoản, email hoặc SĐT)."""
    return service.list_incoming_invitations(user_id)


@router.post("/sharing/invitations/{invitation_id}/accept")
def accept_invitation(
    invitation_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    child_id, member_id = service.accept_invitation(invitation_id, user_id)
    return {"childId": str(child_id), "memberId": str(member_id)}


@router.post("/sharing/invitations/{invitation_id}/decline", status_code=204)
def decline_invitation(
    invitation_id: UUID,
    user_id: UUID = Depends(current_user_id),
    service: SharingService = Depends(get_sharing_service),
):
    service.decline_invitation(invitation_id, user_id)
    return Response(status_code=204)
