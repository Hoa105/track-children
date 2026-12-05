"""Database operations for child sharing."""

import json
from uuid import UUID

from app.features.sharing.entities import (
    ChildInvitation,
    ChildMember,
    ChildMemberPermission,
    InvitationForRecipient,
    InvitationInChild,
    MemberInChild,
    MembershipForUser,
)


def _invitation_from_row(row: dict) -> ChildInvitation:
    return ChildInvitation(
        id=UUID(str(row["id"])),
        child_id=UUID(str(row["child_id"])),
        inviter_id=UUID(str(row["inviter_id"])),
        invitee_email=row["invitee_email"],
        invitee_phone=row["invitee_phone"],
        invitee_user_id=UUID(str(row["invitee_user_id"])) if row["invitee_user_id"] else None,
        invite_code=row["invite_code"],
        relationship=row["relationship"],
        proposed_permissions=row["proposed_permissions"] or {},
        status=row["status"],
        expires_at=row["expires_at"],
        responded_at=row["responded_at"],
        created_at=row["created_at"],
    )


def is_owner(cur, child_id: UUID, user_id: UUID) -> bool:
    cur.execute(
        "SELECT 1 FROM child.children WHERE id=%s AND owner_user_id=%s AND deleted_at IS NULL",
        (str(child_id), str(user_id)),
    )
    return cur.fetchone() is not None


def list_members(cur, child_id: UUID) -> list[dict]:
    cur.execute(
        """
        SELECT m.id, m.user_id, u.display_name, u.email, u.phone, m.relationship,
               coalesce(jsonb_object_agg(p.data_scope, p.access_level)
                 FILTER (WHERE p.data_scope IS NOT NULL), '{}'::jsonb) permissions
        FROM child.child_members m
        JOIN account.users u ON u.id=m.user_id
        LEFT JOIN child.child_member_permissions p ON p.member_id=m.id
        WHERE m.child_id=%s AND m.status='active'
        GROUP BY m.id,u.id ORDER BY m.joined_at
        """,
        (str(child_id),),
    )
    return cur.fetchall()


def find_pending_invitations(cur, child_id: UUID) -> list[dict]:
    cur.execute(
        """SELECT id,invitee_email,invitee_phone,relationship,proposed_permissions,
                  status,expires_at,created_at
           FROM child.child_invitations
           WHERE child_id=%s AND status='pending' AND expires_at>statement_timestamp()
           ORDER BY created_at DESC""",
        (str(child_id),),
    )
    return cur.fetchall()


def lock_active_member(cur, child_id: UUID, member_id: UUID) -> bool:
    cur.execute(
        "SELECT 1 FROM child.child_members WHERE id=%s AND child_id=%s AND status='active' FOR UPDATE",
        (str(member_id), str(child_id)),
    )
    return cur.fetchone() is not None


def insert_sample_member(db, member: ChildMember) -> None:
    db.execute(
        """INSERT INTO child.child_members(id,child_id,user_id,relationship)
           VALUES (%s,%s,%s,%s) ON CONFLICT(child_id,user_id) DO NOTHING""",
        (member.id, member.child_id, member.user_id, member.relationship),
    )


def insert_sample_permission(db, permission: ChildMemberPermission) -> None:
    db.execute(
        """INSERT INTO child.child_member_permissions(member_id,data_scope,access_level)
           VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
        (permission.member_id, permission.data_scope, permission.access_level),
    )


def upsert_permission(cur, permission: ChildMemberPermission) -> None:
    cur.execute(
        """INSERT INTO child.child_member_permissions(member_id,data_scope,access_level)
           VALUES (%s,%s,%s) ON CONFLICT(member_id,data_scope)
           DO UPDATE SET access_level=EXCLUDED.access_level""",
        (str(permission.member_id), permission.data_scope, permission.access_level),
    )


def revoke_member(cur, target: MemberInChild) -> bool:
    cur.execute(
        """UPDATE child.child_members SET status='revoked',ended_at=now()
           WHERE id=%s AND child_id=%s AND status='active'""",
        (str(target.member_id), str(target.child_id)),
    )
    return cur.rowcount > 0


def lock_child(cur, child_id: UUID) -> None:
    cur.execute("SELECT 1 FROM child.children WHERE id=%s FOR UPDATE", (str(child_id),))


def count_used_slots(cur, child_id: UUID) -> int:
    cur.execute(
        """SELECT
             (SELECT count(*) FROM child.child_members WHERE child_id=%s AND status='active') +
             (SELECT count(*) FROM child.child_invitations
                WHERE child_id=%s AND status='pending' AND expires_at>statement_timestamp()) AS used""",
        (str(child_id), str(child_id)),
    )
    return cur.fetchone()["used"]


def find_invitee(cur, email: str | None, phone: str | None) -> UUID | None:
    if email is not None:
        cur.execute("SELECT id FROM account.users WHERE lower(email::text)=lower(%s)", (email,))
    else:
        cur.execute("SELECT id FROM account.users WHERE phone=%s", (phone,))
    row = cur.fetchone()
    return UUID(str(row["id"])) if row else None


def save_invitation(cur, invitation: ChildInvitation) -> ChildInvitation:
    cur.execute(
        """INSERT INTO child.child_invitations
             (child_id,inviter_id,invitee_email,invitee_phone,invitee_user_id,
              invite_code,relationship,proposed_permissions,expires_at)
           VALUES (%s,%s,%s,%s,%s,upper(substr(replace(gen_random_uuid()::text,'-',''),1,12)),%s,%s,
                   statement_timestamp()+interval '7 days')
           RETURNING *""",
        (
            str(invitation.child_id),
            str(invitation.inviter_id),
            invitation.invitee_email,
            invitation.invitee_phone,
            str(invitation.invitee_user_id) if invitation.invitee_user_id else None,
            invitation.relationship,
            json.dumps(invitation.proposed_permissions),
        ),
    )
    return _invitation_from_row(cur.fetchone())


# Lời mời gửi tới user: theo invitee_user_id, hoặc theo email/SĐT khi lúc mời
# người nhận chưa có tài khoản (invitee_user_id còn NULL).
_INVITED_USER = """
    (i.invitee_user_id = %(user)s OR (i.invitee_user_id IS NULL AND (
        (i.invitee_email IS NOT NULL AND i.invitee_email = u.email)
        OR (i.invitee_phone IS NOT NULL AND i.invitee_phone = u.phone))))
"""


def lock_invitation_child(cur, invitation_id: UUID, user_id: UUID) -> bool:
    """Serialize acceptance with invitation creation and other accepts for this child."""
    cur.execute(
        f"""SELECT c.id FROM child.children c
            JOIN child.child_invitations i ON i.child_id = c.id
            JOIN account.users u ON u.id = %(user)s
            WHERE i.id = %(id)s AND i.status = 'pending'
              AND i.expires_at > statement_timestamp()
              AND c.deleted_at IS NULL AND {_INVITED_USER}
            FOR UPDATE OF c""",
        {"id": str(invitation_id), "user": str(user_id)},
    )
    return cur.fetchone() is not None


def lock_pending_invitation(cur, invitation_id: UUID, user_id: UUID) -> ChildInvitation | None:
    cur.execute(
        f"""SELECT i.* FROM child.child_invitations i
            JOIN account.users u ON u.id = %(user)s
            WHERE i.id = %(id)s AND i.status = 'pending' AND i.expires_at > statement_timestamp()
              AND {_INVITED_USER}
            FOR UPDATE OF i""",
        {"id": str(invitation_id), "user": str(user_id)},
    )
    row = cur.fetchone()
    return _invitation_from_row(row) if row else None


def find_incoming_invitations(cur, user_id: UUID) -> list[dict]:
    cur.execute(
        f"""SELECT i.id, i.child_id, c.full_name AS child_name,
                   inviter.display_name AS inviter_name, i.relationship,
                   i.proposed_permissions, i.expires_at, i.created_at
            FROM child.child_invitations i
            JOIN account.users u ON u.id = %(user)s
            JOIN child.children c ON c.id = i.child_id AND c.deleted_at IS NULL
            JOIN account.users inviter ON inviter.id = i.inviter_id
            WHERE i.status = 'pending' AND i.expires_at > statement_timestamp() AND {_INVITED_USER}
            ORDER BY i.created_at DESC""",
        {"user": str(user_id)},
    )
    return cur.fetchall()


def cancel_invitation(cur, target: InvitationInChild) -> bool:
    cur.execute(
        """UPDATE child.child_invitations SET status='cancelled', responded_at=now()
           WHERE id=%s AND child_id=%s AND status='pending'""",
        (str(target.invitation_id), str(target.child_id)),
    )
    return cur.rowcount > 0


def leave_child(cur, target: MembershipForUser) -> UUID | None:
    cur.execute(
        """UPDATE child.child_members SET status='left', ended_at=now()
           WHERE child_id=%s AND user_id=%s AND status='active'
           RETURNING id""",
        (str(target.child_id), str(target.user_id)),
    )
    row = cur.fetchone()
    return UUID(str(row["id"])) if row else None


def owner_id(cur, child_id: UUID) -> UUID | None:
    cur.execute(
        "SELECT owner_user_id FROM child.children WHERE id=%s AND deleted_at IS NULL",
        (str(child_id),),
    )
    row = cur.fetchone()
    return UUID(str(row["owner_user_id"])) if row else None


def is_active_member(cur, child_id: UUID, user_id: UUID) -> bool:
    cur.execute(
        "SELECT 1 FROM child.child_members WHERE child_id=%s AND user_id=%s AND status='active'",
        (str(child_id), str(user_id)),
    )
    return cur.fetchone() is not None


def has_pending_invitation(cur, invitation: ChildInvitation) -> bool:
    cur.execute(
        f"""SELECT 1 FROM child.child_invitations i
            LEFT JOIN account.users u ON u.id = %(user)s
            WHERE i.child_id = %(child)s AND i.status = 'pending'
              AND i.expires_at > statement_timestamp()
              AND (i.invitee_email = %(email)s OR i.invitee_phone = %(phone)s OR {_INVITED_USER})""",
        {
            "child": str(invitation.child_id),
            "email": invitation.invitee_email,
            "phone": invitation.invitee_phone,
            "user": str(invitation.invitee_user_id) if invitation.invitee_user_id else None,
        },
    )
    return cur.fetchone() is not None


def upsert_member(cur, member: ChildMember) -> UUID:
    cur.execute(
        """INSERT INTO child.child_members(child_id,user_id,relationship,status)
           VALUES (%s,%s,%s,%s)
           ON CONFLICT(child_id,user_id) DO UPDATE SET
             relationship=EXCLUDED.relationship,status='active',joined_at=now(),ended_at=NULL
           RETURNING id""",
        (str(member.child_id), str(member.user_id), member.relationship, member.status),
    )
    return UUID(str(cur.fetchone()["id"]))


def mark_invitation_accepted(cur, invitation: ChildInvitation) -> None:
    cur.execute(
        """UPDATE child.child_invitations
           SET status=%s, responded_at=now(), invitee_user_id=%s WHERE id=%s""",
        (invitation.status, str(invitation.invitee_user_id), str(invitation.id)),
    )


def cancel_duplicate_invitations(cur, member: ChildMember) -> None:
    cur.execute(
        f"""UPDATE child.child_invitations i
            SET status='cancelled', responded_at=statement_timestamp()
            FROM account.users u
            WHERE u.id = %(user)s AND i.child_id = %(child)s AND i.status = 'pending'
              AND i.expires_at > statement_timestamp() AND {_INVITED_USER}""",
        {"child": str(member.child_id), "user": str(member.user_id)},
    )


def clear_permissions(cur, target: MemberInChild) -> None:
    """Khi tham gia lại: quyền cũ (trước lần bị thu hồi / rời) không được giữ."""
    cur.execute(
        "DELETE FROM child.child_member_permissions WHERE member_id=%s", (str(target.member_id),)
    )


def decline_invitation(cur, target: InvitationForRecipient) -> bool:
    cur.execute(
        f"""UPDATE child.child_invitations i
            SET status='declined', responded_at=now(), invitee_user_id=%(user)s
            FROM account.users u
            WHERE u.id = %(user)s AND i.id = %(id)s AND i.status = 'pending'
              AND {_INVITED_USER}""",
        {"id": str(target.invitation_id), "user": str(target.user_id)},
    )
    return cur.rowcount > 0
