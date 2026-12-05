"""Admin auth policy. Expected failures are values so transaction writes commit."""
from datetime import timedelta
import re
import secrets
import sqlite3

from app.core import security as sec
from app.core.config import settings
from app.features.auth import rate_limit
from app.features.auth.admin import repository as repo
from app.features.auth.dependencies import current_user
from app.features.auth.entities import AdminSession, AdminUser
from app.features.auth.errors import AuthFailure, failure
from app.features.auth.service import quota
from app.shared.entities import AdminAuditLog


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


def public_admin(user):
    # All active admins have the same authorization class. Authorization is
    # enforced by the backend and is not persisted as role/permission rows.
    return dict(id=str(user['id']), email=str(user['email']), fullName=user['full_name'],
                role='admin', roles=['admin'], permissions=list(ADMIN_PERMISSIONS))


def token_result(user, session, raw):
    expires = min(session['expires_at'], sec.now() + timedelta(minutes=15))
    return dict(accessToken=sec.access_token(user['id'], session['id'], expires,
                audience=settings.auth_admin_audience), tokenType='Bearer',
                expiresIn=max(1, int((expires-sec.now()).total_seconds())),
                admin=public_admin(user), refreshToken=raw, sessionExpiresAt=session['expires_at'])


def verify_password(db, password, hashed):
    if hashed.startswith(('$2a$', '$2b$', '$2y$')):
        return repo.verify_legacy_password(db, password, hashed)
    return sec.verify_password(password, hashed)


def login(db, data, ip, *, repository=repo):
    email = str(data.email).lower()
    identity_key = 'admin-login-email:'+sec.secret_hash(email)
    for key, limit, seconds in [('admin-login-ip:'+ip,30,60), (identity_key,5,900)]:
        if err := quota(None,key,limit,seconds):
            return err
    user = repository.lock_by_email(db,email)
    if not verify_password(db,data.password,user['password_hash'] if user else sec.dummy_hash):
        return failure(401,'INVALID_CREDENTIALS')
    if not user or not user['is_active']:
        return failure(403,'ACCOUNT_UNAVAILABLE')
    try:
        rate_limit.clear(identity_key)
    except (sqlite3.Error,OSError):
        return failure(503,'RATE_LIMIT_UNAVAILABLE')
    if not user['password_hash'].startswith('$argon2'):
        repository.set_password(db, AdminUser(user['id'], password_hash=sec.password_hasher.hash(data.password)))
    raw = secrets.token_urlsafe(48)
    session = repository.create_session(db, AdminSession(
        admin_user_id=user['id'], refresh_token_hash=sec.secret_hash(raw),
        expires_at=sec.now()+timedelta(hours=8),
    ))
    repository.touch_login(db, AdminUser(user['id']))
    return token_result(user,session,raw)


def refresh(db, raw, *, repository=repo):
    hashed = sec.secret_hash(raw)
    user = repository.lock_refresh_user(db,hashed)
    session = repository.lock_refresh_session(db,hashed)
    if not user or not user['is_active'] or not session or session['revoked_at'] or session['expires_at'] <= sec.now():
        return failure(401,'SESSION_EXPIRED')
    replacement = secrets.token_urlsafe(48)
    repository.rotate_session(db, AdminSession(id=session['id'], refresh_token_hash=sec.secret_hash(replacement)))
    return token_result(user,session,replacement)


def logout(db, raw, *, repository=repo):
    repository.revoke_cookie(db, AdminSession(refresh_token_hash=sec.secret_hash(raw)))


def me(db, request):
    user = current_user(request,db,admin=True)
    return user if isinstance(user,AuthFailure) else public_admin(user)


def update_profile(db, request, data, *, repository=repo):
    user = current_user(request, db, admin=True)
    if isinstance(user, AuthFailure):
        return user
    repository.lock_user(db, user['id'])
    user = current_user(request, db, admin=True)
    if isinstance(user, AuthFailure):
        return user
    if user['full_name'] != data.fullName:
        before = {'fullName': user['full_name']}
        user = repository.update_profile(db, AdminUser(user['id'], full_name=data.fullName))
        repository.audit_account_change(db, AdminAuditLog(
            'profile.update', 'admin_user', str(user['id']), admin_user_id=user['id'],
            before_data=before, after_data={'fullName': user['full_name']},
        ))
    return public_admin(user)


def change_password(db, request, data, *, repository=repo):
    if data.newPassword == data.currentPassword or not re.search('[A-Za-z]',data.newPassword) or not re.search('[0-9]',data.newPassword):
        return failure(422,'VALIDATION_ERROR')
    user = current_user(request,db,admin=True)
    if isinstance(user,AuthFailure):
        return user
    repository.lock_user(db,user['id'])
    # Recheck after acquiring lock: concurrent logout/password change must invalidate this request.
    user = current_user(request,db,admin=True)
    if isinstance(user,AuthFailure):
        return user
    if err := quota(None,'admin-password:'+str(user['id']),5,900):
        return err
    if not verify_password(db,data.currentPassword,user['password_hash']):
        return failure(401,'INVALID_CREDENTIALS')
    repository.set_password(db, AdminUser(user['id'], password_hash=sec.password_hasher.hash(data.newPassword)))
    repository.revoke_all(db, AdminSession(admin_user_id=user['id']))
    repository.audit_account_change(db, AdminAuditLog(
        'password.change', 'admin_user', str(user['id']), admin_user_id=user['id'],
    ))
