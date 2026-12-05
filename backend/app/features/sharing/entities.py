"""Persistent records and typed mutation targets for child sharing."""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import ClassVar, Literal
from uuid import UUID


InvitationStatus = Literal["pending", "accepted", "declined", "expired", "cancelled"]
MemberStatus = Literal["active", "revoked", "left"]


@dataclass(frozen=True, slots=True)
class ChildInvitation:
    table: ClassVar[str] = "child.child_invitations"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    inviter_id: UUID
    invitee_email: str | None
    invitee_phone: str | None
    invitee_user_id: UUID | None
    relationship: str | None
    proposed_permissions: dict[str, str]
    id: UUID | None = None
    invite_code: str | None = None
    status: InvitationStatus = "pending"
    expires_at: datetime | None = None
    responded_at: datetime | None = None
    created_at: datetime | None = None

    def accept(self, recipient_id: UUID) -> "ChildInvitation":
        if self.status != "pending":
            raise ValueError("Only a pending invitation can be accepted")
        return replace(self, status="accepted", invitee_user_id=recipient_id)


@dataclass(frozen=True, slots=True)
class ChildMember:
    table: ClassVar[str] = "child.child_members"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    child_id: UUID
    user_id: UUID
    relationship: str | None
    id: UUID | None = None
    status: MemberStatus = "active"
    joined_at: datetime | None = None
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ChildMemberPermission:
    table: ClassVar[str] = "child.child_member_permissions"
    primary_key: ClassVar[tuple[str, ...]] = ("member_id", "data_scope")

    member_id: UUID
    data_scope: str
    access_level: str


@dataclass(frozen=True, slots=True)
class InvitationInChild:
    """Scoped target for cancelling a pending invitation."""

    child_id: UUID
    invitation_id: UUID


@dataclass(frozen=True, slots=True)
class InvitationForRecipient:
    """Scoped target for responding to an invitation."""

    invitation_id: UUID
    user_id: UUID


@dataclass(frozen=True, slots=True)
class MemberInChild:
    """Scoped target for revoking a member without loading the whole row."""

    child_id: UUID
    member_id: UUID


@dataclass(frozen=True, slots=True)
class MembershipForUser:
    """Scoped target for leaving a child profile."""

    child_id: UUID
    user_id: UUID
