"""Short-lived server-owned capabilities. Callers own the PostgreSQL transaction."""
import hashlib
import hmac
import json
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from app.core import security as sec
from app.core.config import settings
from app.features.auth.errors import AuthFailure, failure
from app.features.auth.registration import legal, configured
from app.features.auth import sms, rate_limit
from app.features.auth import storage_validation as shapes

from app.features.auth import repository as accounts
from app.features.auth import transaction_repository as records
from app.features.auth.entities import (
    AccountUser,
    AuthConsentReceipt,
    AuthTransaction,
)


def ready():
    if not settings.auth_v2_enabled:
        return failure(503, 'AUTH_V2_UNAVAILABLE')
    if len(settings.auth_secret) < 32 or (settings.app_env != 'local' and len(settings.auth_otp_secret) < 32):
        return failure(503, 'AUTH_NOT_CONFIGURED')
    try:
        if not Path(settings.auth_password_blocklist_path).read_text(encoding='utf-8').strip():
            raise ValueError()
    except (OSError, ValueError):
        return failure(503, 'PASSWORD_POLICY_UNAVAILABLE')
    if settings.app_env!='local':
        try:
            manifest=json.loads(Path(settings.auth_password_blocklist_path).with_name('blocklist-manifest.json').read_text(encoding='utf-8'))
            raw=Path(settings.auth_password_blocklist_path).read_bytes()
            if manifest['entries']<10000 or not hmac.compare_digest(manifest['sha256'],hashlib.sha256(raw).hexdigest()):
                raise ValueError()
        except (OSError,ValueError,TypeError,KeyError):
            return failure(503,'PASSWORD_POLICY_UNAVAILABLE')


def quota(key, limit, seconds):
    try:
        wait = rate_limit.consume('v2:' + key, limit, seconds)
        return failure(429, 'RATE_LIMITED', retry=wait) if wait else None
    except (OSError, sqlite3.Error):
        return failure(503, 'RATE_LIMIT_UNAVAILABLE')


def documents():
    docs = legal()
    if isinstance(docs, AuthFailure):
        return docs
    snapshot = [{'type': d['docType'], 'version': d['version'],
                 'sha256': sec.secret_hash(d['content'])} for d in docs]
    snapshot.sort(key=lambda d: d['type'])
    if not shapes.valid_documents(snapshot):
        return failure(503, 'LEGAL_DOCUMENTS_UNAVAILABLE')
    return snapshot, sec.secret_hash(json.dumps(snapshot, sort_keys=True, ensure_ascii=False))


def consent(db, user_id, tx_id, digest, accepted):
    current = documents()
    if isinstance(current, AuthFailure):
        return current
    snapshot, expected = current
    if not accepted:
        return failure(422, 'LEGAL_CONSENT_REQUIRED')
    if not hmac.compare_digest(digest, expected):
        return failure(409, 'LEGAL_DOCUMENTS_CHANGED')
    records.insert_consent(db, AuthConsentReceipt(user_id=user_id, transaction_id=tx_id, documents=snapshot))


def create(db, purpose, *, user_id=None, session_id=None, target=None, channel=None, metadata=None, minutes=10):
    shapes.validate_metadata(purpose, {} if metadata is None else metadata)
    if session_id:
        owner = accounts.session_owner(db, session_id)
        if not owner or str(owner['user_id']) != str(user_id):
            raise ValueError('Auth transaction session owner mismatch')
    token = secrets.token_urlsafe(48)
    row = records.insert_transaction(db, AuthTransaction(
              purpose=purpose,
              user_id=user_id,
              session_id=session_id,
              target=target,
              channel=channel,
              secret_hash=sec.secret_hash(token),
              metadata=metadata or {},
              expires_at=sec.now() + timedelta(minutes=minutes),
              created_at=sec.now(),
          ))
    return row, token


def ticket(row, token):
    result = {'transactionId': str(row['id']), 'transactionToken': token,
              'expiresAt': row['expires_at'], 'resendAvailableAt': row['resend_at']}
    if row['target']:
        target = row['target']
        result['targetMasked'] = (target[:1]+'***@'+target.split('@',1)[1]) if '@' in target else target[:3]+'******'+target[-3:]
    return result


def load(db, data, purpose, *, allow_expired=False, allow_consumed=False):
    row = records.lock_transaction(db, data.transactionId)
    if (not row or row['purpose'] != purpose or shapes.SYSTEM_KEYS.intersection(row['metadata'])
            or row['metadata'].get('legacyCode') or (row['consumed_at'] and not allow_consumed) or row['invalidated_at']
            or (row['expires_at'] <= sec.now() and not allow_expired)
            or row['created_at']+timedelta(minutes=30) <= sec.now()
            or not hmac.compare_digest(row['secret_hash'], sec.secret_hash(data.transactionToken))):
        return failure(401, 'TRANSACTION_INVALID')
    return row


def consume(db, row):
    records.consume(db, AuthTransaction(consumed_at=sec.now(), id=row['id']))


def request_digest(data):
    payload=data.model_dump(mode='json',exclude={'transactionToken'})
    return hmac.new(settings.auth_secret.encode(),
                    ('auth-completion:'+json.dumps(payload,sort_keys=True,ensure_ascii=False)).encode(),
                    hashlib.sha256).hexdigest()


def mark_completed(db,row,data,user_id):
    metadata={**row['metadata'],'completion':{'digest':request_digest(data),'userId':str(user_id)}}
    records.complete(db, AuthTransaction(metadata=metadata, consumed_at=sec.now(), id=row['id']))


def replay_result(db,row,data,*,reset=False):
    completion=row['metadata'].get('completion',{})
    if not row['consumed_at'] or not hmac.compare_digest(completion.get('digest',''),request_digest(data)):
        return failure(401,'TRANSACTION_INVALID')
    owner=accounts.user_status(db, completion.get('userId'))
    if not owner or owner['status']!='active':
        return failure(401,'TRANSACTION_INVALID')
    # Report the previous commit; never replay credentials or undo newer changes.
    return {'reset':True,'alreadyCompleted':True} if reset else {'completed':True,'requiresLogin':True}


def hash_code(raw, tx_id):
    return hmac.new((settings.auth_otp_secret or settings.auth_secret).encode(),
                    f'{tx_id}:{raw}'.encode(), hashlib.sha256).hexdigest()


def send(db, row, token, ip, *, ip_is_hash=False):
    if row['channel']=='email' and row['user_id']:
        from app.features.auth.notices import relay_disabled
        if relay_disabled(db,row['user_id'],row['target']):
            return failure(503,'OTP_DELIVERY_UNAVAILABLE')
    if not configured(row['channel']):
        return failure(503, 'OTP_DELIVERY_UNAVAILABLE')
    if row['resend_at'] and row['resend_at'] > sec.now():
        return failure(429,'RATE_LIMITED',retry=max(1,int((row['resend_at']-sec.now()).total_seconds())+1))
    error=quota('otp-cooldown:'+row['purpose']+':'+sec.secret_hash(row['target']),1,60)
    if error:
        return error
    for key, limit, window in [('otp-target:'+sec.secret_hash(row['target']),settings.auth_otp_target_limit,3600),
                                ('otp-ip:'+(ip if ip_is_hash else sec.secret_hash(ip)),settings.auth_otp_ip_limit,3600), ('otp-global',settings.auth_otp_global_limit,3600)]:
        error = quota(key,limit,window)
        if error:
            return error
    raw = f'{secrets.randbelow(1000000):06d}'
    preview = settings.auth_otp_preview and settings.app_env == 'local'
    # Delivery acceptance precedes replacing the old code. A failed/uncertain
    # send never makes the new code valid; the old code retains its deadline.
    if not preview and not sms.send_code(row['channel'],row['target'],raw):
        return failure(503,'OTP_DELIVERY_UNAVAILABLE')
    row = records.set_delivery_code(db, AuthTransaction(
              code_hash=hash_code(raw, row['id']),
              expires_at=sec.now() + timedelta(minutes=5),
              resend_at=sec.now() + timedelta(seconds=60),
              id=row['id'],
          ))
    result = ticket(row,token) if token is not None else {'expiresAt':row['expires_at'],'resendAvailableAt':row['resend_at']}
    result['deliveryStatus'] = 'preview' if preview else 'sent'
    if preview:
        result['devOtp'] = raw
    return result


def verify(db, row, code):
    if row['verified_at']:
        if hmac.compare_digest(row['metadata'].get('verifiedCodeHash',''),hash_code(code,row['id'])):
            return row
        return failure(401,'TRANSACTION_INVALID')
    if not row['code_hash']:
        return failure(401,'TRANSACTION_INVALID')
    if row['attempt_count'] >= 5:
        return failure(429,'OTP_ATTEMPTS_EXCEEDED')
    if not hmac.compare_digest(hash_code(code,row['id']),row['code_hash']):
        metadata={**row['metadata'],'failureTimes':[*row['metadata'].get('failureTimes',[]),sec.now().isoformat()]}
        records.record_failed_code(db, AuthTransaction(metadata=metadata, id=row['id']))
        left = 4-row['attempt_count']
        return failure(400 if left else 429,'OTP_INVALID' if left else 'OTP_ATTEMPTS_EXCEEDED',details={'attemptsRemaining':left})
    metadata={**row['metadata'],'verifiedCodeHash':row['code_hash']}
    return records.verify_code(db, AuthTransaction(
               verified_at=sec.now(),
               metadata=metadata,
               expires_at=sec.now() + timedelta(minutes=10),
               id=row['id'],
           ))


def invalidate_other(db, user_id, exclude=None):
    records.invalidate_other(db, AuthTransaction(invalidated_at=sec.now(), user_id=user_id, id=exclude))


def record_device(db, user_id, device):
    if device.deviceId:
        # Lock the owning row: concurrent logins cannot overwrite each other's
        # MRU updates. This bounded cache is a risk signal, never authentication.
        user=accounts.lock_known_devices(db, user_id)
        if not shapes.valid_devices(user['auth_known_devices']):
            raise ValueError('Invalid existing auth device cache; review before updating')
        digest=sec.secret_hash(device.deviceId)
        previous=[entry for entry in user['auth_known_devices'] if entry['hash'] != digest]
        known=[{'hash':digest,'lastAuthenticatedAt':sec.now().isoformat()},*previous][:16]
        accounts.save_known_devices(db, AccountUser(auth_known_devices=known, id=user_id))


def known_devices(user):
    from datetime import datetime
    if not shapes.valid_devices(user['auth_known_devices']):
        return set()  # Malformed history never establishes a familiar device.
    return {entry['hash'] for entry in user['auth_known_devices']
            if datetime.fromisoformat(entry['lastAuthenticatedAt'])>sec.now()-timedelta(days=90)}
