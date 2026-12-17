"""Registration against the consolidated 009 schema.

Lock order is subject -> code. Signed, purpose-scoped challenges replace the
removed registration_challenges table; only hashes of OTPs are persisted.
"""
import hmac
import json
import secrets
from dataclasses import replace
from datetime import timedelta, datetime
from pathlib import Path
from uuid import UUID, uuid4

import jwt
import psycopg

from app.core import security as sec
from app.core.config import settings
from app.features.auth.errors import AuthFailure, failure
from app.features.auth import code_storage
from app.features.auth import legacy_code_repository as legacy

from app.features.auth import repository as accounts
from app.features.auth.entities import (
    AccountUser,
    VerifiedContact,
)


def legal():
    # Reviewed content is deployed as a file, not reconstructed from deleted tables.
    try:
        docs = json.loads(Path(settings.legal_documents_path).read_text(encoding="utf-8"))
        if not isinstance(docs, list) or len(docs) != 3 or {d['docType'] for d in docs} != {'terms', 'privacy', 'data_policy'}:
            raise ValueError()
        for d in docs:
            if not d['content'].strip() or not d['version'].strip() or d['isRequired'] is not True:
                raise ValueError()
            effective = datetime.fromisoformat(d['effectiveAt'].replace('Z', '+00:00'))
            if effective.tzinfo is None or effective > sec.now():
                raise ValueError()
        return docs
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return failure(503, 'LEGAL_DOCUMENTS_UNAVAILABLE')


def configured(channel):
    from app.features.auth.simulation import enabled
    if enabled():return True
    if settings.auth_otp_preview and settings.app_env == 'local':
        return True
    if channel == 'email' and settings.email_provider == 'brevo':
        return bool(settings.brevo_api_key and settings.brevo_sender_email)
    if channel == 'email' and settings.email_provider == 'smtp2go':
        return bool(settings.smtp2go_api_key and settings.smtp2go_sender_email)
    if channel == 'email' and settings.email_provider == 'resend':
        return bool(settings.resend_api_key and settings.resend_sender_email)
    if channel == 'email' and settings.email_provider != 'webhook':
        return False
    url = getattr(settings, channel + '_webhook_url' if channel == 'email' else 'sms_webhook_url')
    token = getattr(settings, channel + '_webhook_token' if channel == 'email' else 'sms_webhook_token')
    return url.startswith('https://') and bool(token)


def challenge(user, code):
    token = jwt.encode({
        'sub': str(user['id']), 'vid': str(code['id']), 'purpose': 'verify_contact',
        'iat': sec.now(), 'exp': sec.now() + timedelta(minutes=30),
        'iss': settings.auth_issuer, 'aud': 'track-children-registration',
    }, settings.auth_secret, algorithm='HS256')
    target = code['target']
    masked = (target[:1] + '***@' + target.split('@', 1)[1]) if code['channel'] == 'email' else target[:3] + '******' + target[-3:]
    return {'requiresOtp': True, 'verificationId': str(code['id']),
            'registrationToken': token, 'channel': code['channel'], 'targetMasked': masked,
            'expiresAt': code['expires_at'],
            'resendAvailableAt': code['created_at'] + timedelta(seconds=60), 'deliveryStatus': 'sent'}


def issue(db, user):
    channel = 'email' if user['email'] else 'sms'
    target = str(user['email'] or user['phone'])
    if not configured(channel):
        return failure(503, 'OTP_DELIVERY_UNAVAILABLE'), None
    # Transaction-scoped lock makes limits consistent across API workers. The
    # global hourly ceiling bounds abuse without a new rate-limit table.
    accounts.lock_registration_issuance(db)
    previous = code_storage.verification_record(db, target=target, user_id=user['id'])
    recent = legacy.recent_codes(db, previous, sec.now()-timedelta(hours=1))
    if recent['latest'] and recent['latest'] + timedelta(seconds=60) > sec.now():
        return failure(429, 'RATE_LIMITED', retry=max(1, int((recent['latest']+timedelta(seconds=60)-sec.now()).total_seconds())+1)), None
    if recent['contact'] >= 5 or recent['total'] >= 100:
        return failure(429, 'RATE_LIMITED', retry=3600), None
    legacy.consume_previous(db, replace(previous, consumed_at=sec.now()))
    vid, raw = uuid4(), f'{secrets.randbelow(1000000):06d}'
    code = code_storage.insert(db, user['id'], channel, target, vid,
        sec.otp_hash(raw,str(vid)), sec.now()+timedelta(minutes=5))
    result = challenge(user, code)
    if settings.auth_otp_preview and settings.app_env == 'local':
        result.update(deliveryStatus='preview', devOtp=raw)
        return result, None
    return result, (channel, target, raw)


def register(db, data, ip):
    if not data.acceptedTerms:
        return failure(422, 'LEGAL_CONSENT_REQUIRED', fields={'acceptedTerms': 'required'}), None
    docs = legal()
    if isinstance(docs, AuthFailure):
        return docs, None
    channel = 'email' if data.email else 'sms'
    if not configured(channel):
        return failure(503, 'OTP_DELIVERY_UNAVAILABLE'), None
    email = str(data.email).lower() if data.email else None
    contact = email or data.phone
    # Serialize same-contact registration, including the initially absent row.
    accounts.lock_operation(db, 'registration:' + contact)
    user = accounts.lock_by_contact(db, email, data.phone)
    if user:
        if user['status'] != 'pending' or not sec.verify_password(data.password,user['password_hash']):
            return failure(409, 'ACCOUNT_CONFLICT'), None
        # Resume only with the existing password; never overwrite a pending identity.
        return issue(db,user)
    try:
        with db.transaction():
            user = accounts.insert_pending_user(db, AccountUser(
                email=email,
                phone=data.phone,
                password_hash=sec.password_hasher.hash(data.password),
                display_name=data.displayName,
                default_relationship=data.defaultRelationship,
                consented_at=sec.now(),
            ))
            result, delivery = issue(db,user)
            if isinstance(result, AuthFailure):
                accounts.delete_pending_user(db, AccountUser(id=user['id']))
            return result, delivery
    except psycopg.errors.UniqueViolation:
        return failure(409,'ACCOUNT_CONFLICT'), None


def subject(db, data):
    try:
        claims = jwt.decode(data.registrationToken,settings.auth_secret,algorithms=['HS256'],
            issuer=settings.auth_issuer,audience='track-children-registration',
            options={'require':['sub','vid','purpose','exp','iat']})
        if claims['purpose'] != 'verify_contact' or UUID(claims['vid']) != data.verificationId:
            raise ValueError()
        uid = UUID(claims['sub'])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        return failure(401,'REGISTRATION_CHALLENGE_INVALID')
    user = accounts.lock_account(db, uid)
    code = legacy.lock_code(db, code_storage.verification_record(db, id=data.verificationId, user_id=uid))
    if not user or user['status'] != 'pending' or not code or code['consumed_at']:
        return failure(401,'REGISTRATION_CHALLENGE_INVALID')
    if code['target'] != str(user['email'] if code['channel']=='email' else user['phone']):
        return failure(401,'REGISTRATION_CHALLENGE_INVALID')
    return user, code


def verify(db, data, ip):
    from app.features.auth.service import new_session, public_user
    pair = subject(db,data)
    if isinstance(pair,AuthFailure):
        return pair
    user,code = pair
    entry = code_storage.verification_record(db, id=code['id'])
    if code['expires_at'] <= sec.now():
        return failure(400,'OTP_EXPIRED')
    if code['attempt_count'] >= 5:
        return failure(429,'OTP_ATTEMPTS_EXCEEDED')
    if not hmac.compare_digest(code['code_hash'],sec.otp_hash(data.code,str(code['id']))):
        legacy.increment_attempts(db, entry)
        remaining = 4-code['attempt_count']
        return failure(400 if remaining else 429,'OTP_INVALID' if remaining else 'OTP_ATTEMPTS_EXCEEDED', details={'attemptsRemaining':remaining})
    legacy.verify_and_consume(db, replace(entry, verified_at=sec.now(), consumed_at=sec.now()))
    column = 'email_verified_at' if code['channel']=='email' else 'phone_verified_at'
    user = accounts.activate_verified_contact(db, VerifiedContact(verified_at=sec.now(), user_id=user['id']), column)
    return {**new_session(db,user,data.device,data.rememberMe,ip),'user':public_user(user)}


def resend(db, data, ip):
    pair = subject(db,data)
    if isinstance(pair,AuthFailure):
        return pair,None
    return issue(db,pair[0])
