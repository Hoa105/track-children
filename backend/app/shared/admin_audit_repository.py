"""Write audit events within the admin operation's transaction."""

import json

from app.shared.entities import AdminAuditLog


def append_audit(cur, entry: AdminAuditLog) -> None:
    cur.execute(
        """INSERT INTO admin.admin_audit_logs
           (admin_user_id, action, entity_type, entity_id, before_data, after_data)
           VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
        (
            entry.admin_user_id, entry.action, entry.entity_type, entry.entity_id,
            json.dumps(entry.before_data, default=str) if entry.before_data is not None else None,
            json.dumps(entry.after_data, default=str) if entry.after_data is not None else None,
        ),
    )
