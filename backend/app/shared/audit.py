"""Nhật ký thao tác của admin (admin.admin_audit_logs)."""

from app.shared.admin_audit_repository import append_audit
from app.shared.entities import AdminAuditLog


def audit(cur, role: str, action: str, entity_type: str, entity_id, before, after) -> None:
    # Chưa có admin_user_id thật (DEV_AUTH) — ghi vai trò vào after_data để truy vết
    append_audit(cur, AdminAuditLog(
        action=action, entity_type=entity_type, entity_id=str(entity_id),
        before_data=before or None, after_data={**(after or {}), "_actor_role": role},
    ))
