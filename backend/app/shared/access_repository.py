"""Read the effective permission for a child data scope."""


def child_access(cur, child_id, user_id, scope):
    cur.execute(
        """
        SELECT c.id, c.date_of_birth,
               CASE WHEN c.owner_user_id = %(user)s THEN 'edit'
                    ELSE coalesce(p.access_level, 'none') END AS access
        FROM child.children c
        LEFT JOIN child.child_members m
          ON m.child_id = c.id AND m.user_id = %(user)s AND m.status = 'active'
        LEFT JOIN child.child_member_permissions p
          ON p.member_id = m.id AND p.data_scope = %(scope)s
        WHERE c.id = %(child)s AND c.deleted_at IS NULL
        """,
        {"user": str(user_id), "child": str(child_id), "scope": scope},
    )
    return cur.fetchone()
