"""Writes to the child data change log in the caller's transaction."""

import json

from app.shared.entities import ChildDataChangeLog


def log_change(cur, entry: ChildDataChangeLog) -> None:
    cur.execute(
        """INSERT INTO child.child_data_change_logs
           (child_id,user_id,data_scope,entity_type,entity_id,action,changes)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (
            str(entry.child_id),
            str(entry.user_id) if entry.user_id is not None else None,
            entry.data_scope,
            entry.entity_type,
            str(entry.entity_id) if entry.entity_id is not None else None,
            entry.action,
            json.dumps(entry.changes) if entry.changes is not None else None,
        ),
    )
