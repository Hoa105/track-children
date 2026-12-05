"""Business rules and transactions for child sharing."""

from collections.abc import Callable
from uuid import UUID

from psycopg2.extensions import connection as Connection

from app.features.sharing.entities import (
    ChildInvitation,
    ChildMember,
    ChildMemberPermission,
    InvitationForRecipient,
    InvitationInChild,
    MemberInChild,
    MembershipForUser,
)
from app.features.sharing.errors import SharingError, SharingErrorKind
from app.shared.entities import ChildDataChangeLog

MAX_SHARED_SLOTS = 3  # thành viên đang hoạt động + lời mời đang chờ


class SharingService:
    def __init__(self, conn: Connection, repository, log_change: Callable[..., None]):
        self._conn = conn
        self._repository = repository
        self._log_change = log_change

    def _require_owner(self, child_id: UUID, user_id: UUID) -> None:
        with self._conn.cursor() as cur:
            owned = self._repository.is_owner(cur, child_id, user_id)
        if not owned:
            raise SharingError(SharingErrorKind.NOT_FOUND, "Không tìm thấy hồ sơ trẻ")


    def get_sharing(self, child_id: UUID, user_id: UUID) -> dict:
        self._require_owner(child_id, user_id)
        with self._conn.cursor() as cur:
            members = self._repository.list_members(cur, child_id)
            invitations = self._repository.find_pending_invitations(cur, child_id)
            remaining_slots = max(0, MAX_SHARED_SLOTS - self._repository.count_used_slots(cur, child_id))
        return {"members": members, "invitations": invitations, "remainingSlots": remaining_slots}


    def update_member_permissions(
        self, child_id: UUID, member_id: UUID, user_id: UUID,
        permissions: dict[str, str],
    ) -> None:
        self._require_owner(child_id, user_id)
        with self._conn, self._conn.cursor() as cur:
            if not self._repository.lock_active_member(cur, child_id, member_id):
                raise SharingError(SharingErrorKind.NOT_FOUND, "Không tìm thấy thành viên")
            for scope, level in permissions.items():
                self._repository.upsert_permission(cur, ChildMemberPermission(member_id, scope, level))
                self._log_change(
                    cur,
                    ChildDataChangeLog(
                        child_id, user_id, scope, "caregiver_permission", member_id,
                        "update", {"accessLevel": level},
                    ),
                )


    def revoke_member(self, child_id: UUID, member_id: UUID, user_id: UUID) -> None:
        self._require_owner(child_id, user_id)
        with self._conn, self._conn.cursor() as cur:
            if self._repository.revoke_member(cur, MemberInChild(child_id, member_id)):
                self._log_change(
                    cur,
                    ChildDataChangeLog(
                        child_id, user_id, "profile", "caregiver", member_id,
                        "delete", {"revoked": True},
                    ),
                )


    def create_invitation(
        self,
        child_id: UUID,
        user_id: UUID,
        *,
        email: str | None,
        phone: str | None,
        relationship: str,
        permissions: dict[str, str],
    ) -> ChildInvitation:
        self._require_owner(child_id, user_id)
        with self._conn, self._conn.cursor() as cur:
            self._repository.lock_child(cur, child_id)
            invitee_id = self._repository.find_invitee(cur, email, phone)
            if invitee_id == user_id:
                raise SharingError(SharingErrorKind.INVALID_REQUEST, "Bạn không thể tự mời chính mình")
            if invitee_id is not None and self._repository.is_active_member(cur, child_id, invitee_id):
                raise SharingError(SharingErrorKind.CONFLICT, "Người này đã được chia sẻ hồ sơ bé")
            invitation = ChildInvitation(
                child_id=child_id,
                inviter_id=user_id,
                invitee_email=email,
                invitee_phone=phone,
                invitee_user_id=invitee_id,
                relationship=relationship,
                proposed_permissions=dict(permissions),
            )
            if self._repository.has_pending_invitation(cur, invitation):
                raise SharingError(SharingErrorKind.CONFLICT, "Đã có lời mời đang chờ cho người này")
            if self._repository.count_used_slots(cur, child_id) >= MAX_SHARED_SLOTS:
                raise SharingError(
                    SharingErrorKind.CONFLICT, f"Hồ sơ đã đủ {MAX_SHARED_SLOTS} vị trí chia sẻ"
                )
            return self._repository.save_invitation(cur, invitation)


    def cancel_invitation(
        self, child_id: UUID, invitation_id: UUID, user_id: UUID,
    ) -> None:
        self._require_owner(child_id, user_id)
        with self._conn, self._conn.cursor() as cur:
            if not self._repository.cancel_invitation(cur, InvitationInChild(child_id, invitation_id)):
                raise SharingError(SharingErrorKind.NOT_FOUND, "Lời mời không còn hiệu lực")


    def list_incoming_invitations(self, user_id: UUID) -> dict:
        with self._conn.cursor() as cur:
            invitations = self._repository.find_incoming_invitations(cur, user_id)
        return {"invitations": invitations}


    def leave_child(self, child_id: UUID, user_id: UUID) -> None:
        """Người được chia sẻ tự rời hồ sơ; chủ hồ sơ không rời được (phải bàn giao)."""
        with self._conn, self._conn.cursor() as cur:
            if self._repository.owner_id(cur, child_id) == user_id:
                raise SharingError(
                    SharingErrorKind.CONFLICT, "Chủ hồ sơ không thể rời hồ sơ của bé"
                )
            member_id = self._repository.leave_child(cur, MembershipForUser(child_id, user_id))
            if member_id is None:
                raise SharingError(SharingErrorKind.NOT_FOUND, "Không tìm thấy hồ sơ trẻ")
            self._log_change(
                cur,
                ChildDataChangeLog(
                    child_id, user_id, "profile", "caregiver", member_id, "delete", {"left": True},
                ),
            )


    def accept_invitation(self, invitation_id: UUID, user_id: UUID) -> tuple[UUID, UUID]:
        with self._conn, self._conn.cursor() as cur:
            if not self._repository.lock_invitation_child(cur, invitation_id, user_id):
                raise SharingError(SharingErrorKind.NOT_FOUND, "Lời mời không còn hiệu lực")
            invitation = self._repository.lock_pending_invitation(cur, invitation_id, user_id)
            if invitation is None:
                raise SharingError(SharingErrorKind.NOT_FOUND, "Lời mời không còn hiệu lực")
            if self._repository.owner_id(cur, invitation.child_id) == user_id:
                raise SharingError(SharingErrorKind.CONFLICT, "Bạn đã là chủ hồ sơ của bé")
            if self._repository.is_active_member(cur, invitation.child_id, user_id):
                raise SharingError(SharingErrorKind.CONFLICT, "Bạn đã được chia sẻ hồ sơ bé")
            member = ChildMember(invitation.child_id, user_id, invitation.relationship)
            member_id = self._repository.upsert_member(cur, member)
            self._repository.clear_permissions(cur, MemberInChild(invitation.child_id, member_id))
            for scope, level in invitation.proposed_permissions.items():
                self._repository.upsert_permission(cur, ChildMemberPermission(member_id, scope, level))
            self._repository.mark_invitation_accepted(cur, invitation.accept(user_id))
            self._repository.cancel_duplicate_invitations(cur, member)
        return invitation.child_id, member_id


    def decline_invitation(self, invitation_id: UUID, user_id: UUID) -> None:
        with self._conn, self._conn.cursor() as cur:
            if not self._repository.decline_invitation(cur, InvitationForRecipient(invitation_id, user_id)):
                raise SharingError(SharingErrorKind.NOT_FOUND, "Lời mời không còn hiệu lực")
