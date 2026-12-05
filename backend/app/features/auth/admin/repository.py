"""Parameterized SQL; callers own transactions. Lock order: user, then session."""
from psycopg.types.json import Jsonb
from app.features.auth.entities import AdminSession, AdminUser
from app.shared.entities import AdminAuditLog


# The current auth design has one authorization class for every active admin.
# Keep the concrete permission codes in the login/profile payload so clients do
# not have to guess that an empty list means full access.
ADMIN_PERMISSIONS = (
    'report.read',
    'user.read',
    'user.lock',
    'user.recover',
    'child.stats',
    'child.support_view',
    'criteria.write',
    'assessment.read',
    'assessment.write',
    'assessment.review',
    'assessment.publish',
    'activity.write',
    'health.write',
    'reference.write',
    'kb.manage',
    'chatbot.monitor',
    'community.moderate',
    'notification.write',
    'legal.write',
    'admin.manage',
    'audit.read',
)


def lock_by_email(db, email):
    return db.execute('SELECT * FROM admin.admin_users WHERE email=%s FOR UPDATE', (email,)).fetchone()


def lock_user(db, uid):
    return db.execute('SELECT * FROM admin.admin_users WHERE id=%s FOR UPDATE', (uid,)).fetchone()


def verify_legacy_password(db, password, hashed):
    # pgcrypto truncates bcrypt inputs at 72 bytes; refuse ambiguous long inputs.
    if '\x00' in password or len(password.encode('utf-8')) > 72:
        return False
    return db.execute('SELECT crypt(%s,%s)=%s AS valid', (password, hashed, hashed)).fetchone()['valid']


def set_password(db, entry: AdminUser):
    db.execute('UPDATE admin.admin_users SET password_hash=%s,updated_at=now() WHERE id=%s',
               (entry.password_hash, entry.id))


def update_profile(db, entry: AdminUser):
    return db.execute('''UPDATE admin.admin_users SET full_name=%s,updated_at=now()
        WHERE id=%s RETURNING *''', (entry.full_name, entry.id)).fetchone()


def audit_account_change(db, entry: AdminAuditLog):
    # Callers pass only non-secret profile fields, never credential/session data.
    db.execute('''INSERT INTO admin.admin_audit_logs
        (admin_user_id,action,entity_type,entity_id,before_data,after_data)
        VALUES (%s,%s,%s,%s,%s,%s)''',
        (entry.admin_user_id, entry.action, entry.entity_type, entry.entity_id,
         Jsonb(entry.before_data) if entry.before_data is not None else None,
         Jsonb(entry.after_data) if entry.after_data is not None else None))


def create_session(db, entry: AdminSession):
    session = db.execute('''INSERT INTO admin.admin_sessions(admin_user_id,refresh_token_hash,expires_at)
        VALUES (%s,%s,%s) RETURNING *''',
        (entry.admin_user_id, entry.refresh_token_hash, entry.expires_at)).fetchone()
    return session


def touch_login(db, entry: AdminUser):
    db.execute('UPDATE admin.admin_users SET last_login_at=now() WHERE id=%s', (entry.id,))


def lock_refresh_user(db, hashed):
    return db.execute('''SELECT u.* FROM admin.admin_users u WHERE u.id=(SELECT admin_user_id
        FROM admin.admin_sessions WHERE refresh_token_hash=%s) FOR UPDATE''', (hashed,)).fetchone()


def lock_refresh_session(db, hashed):
    return db.execute('SELECT * FROM admin.admin_sessions WHERE refresh_token_hash=%s FOR UPDATE', (hashed,)).fetchone()


def rotate_session(db, entry: AdminSession):
    db.execute('UPDATE admin.admin_sessions SET refresh_token_hash=%s WHERE id=%s',
               (entry.refresh_token_hash, entry.id))


def revoke_cookie(db, entry: AdminSession):
    db.execute('''UPDATE admin.admin_sessions SET revoked_at=COALESCE(revoked_at,now())
        WHERE refresh_token_hash=%s''', (entry.refresh_token_hash,))


def revoke_all(db, entry: AdminSession):
    db.execute('UPDATE admin.admin_sessions SET revoked_at=COALESCE(revoked_at,now()) WHERE admin_user_id=%s',
               (entry.admin_user_id,))


def profile(db, user):
    # All active admins have the same authorization class. Authorization is
    # enforced by the backend and is not persisted as role/permission rows.
    return dict(id=str(user['id']), email=str(user['email']), fullName=user['full_name'],
                role='admin', roles=['admin'], permissions=list(ADMIN_PERMISSIONS))


def find_access_identity(db, parameters):
    return db.execute('''SELECT u.*, CASE WHEN u.is_active THEN 'active' ELSE 'locked' END AS status,
        s.expires_at AS session_expiry,s.revoked_at AS session_revoked
        FROM admin.admin_users u JOIN admin.admin_sessions s ON s.admin_user_id=u.id
        WHERE u.id=%s AND s.id=%s''', parameters).fetchone()


def find_permission(db, parameters):
    return db.execute('''SELECT %s AS code
        FROM admin.admin_users
        WHERE id=%s AND is_active=true''', (parameters[1], parameters[0])).fetchone()
