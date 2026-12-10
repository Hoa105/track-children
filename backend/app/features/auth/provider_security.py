"""Explicit provider changes, account deletion and signed Apple events."""
import json
import math
from datetime import timedelta
import jwt
import psycopg
from app.core import security as sec
from app.core.config import settings
from app.features.auth import transactions as tx,social,account_security as security
from app.features.auth.errors import AuthFailure,failure
from app.features.auth.notices import enqueue

from app.features.auth import repository as accounts
from app.features.auth import identity_repository as identities
from app.features.auth import transaction_repository as records
from app.features.auth.entities import (
    AccountUser,
    AuthTransaction,
    SocialIdentity,
    UserSession,
)
from app.features.notifications.entities import DeviceTokensForUser

def proof(db,user,data,provider):
    if not data or data.provider!=provider:
        return failure(401,'SOCIAL_REAUTH_REQUIRED')
    claims=social.verify_identity(data)
    if isinstance(claims,AuthFailure):
        return claims
    if not security.fresh_provider(claims):
        return failure(401,'SOCIAL_REAUTH_REQUIRED')
    from app.features.auth.flows import consume_apple_challenge
    error=consume_apple_challenge(db,data)
    return error or claims

def link(db,request,data):
    provider=data.credential.provider
    pair=security.grant(db,request,data,'link_'+provider)
    if isinstance(pair,AuthFailure):return pair
    user,sid,row=pair
    claims=proof(db,user,data.credential,provider)
    if isinstance(claims,AuthFailure):return claims
    try:
        with db.transaction():
            existing=identities.identity_subject(db, user['id'], provider)
            if existing:
                return failure(409,'PROVIDER_ALREADY_LINKED')
            identities.insert(db, SocialIdentity(provider=provider, subject=claims['sub'], user_id=user['id']))
    except psycopg.errors.UniqueViolation:
        return failure(409,'SOCIAL_ACCOUNT_CONFLICT')
    tx.consume(db,row);security.changed(db,user['id'],row['id']);enqueue(db,user,'provider_changed')
    return {'linked':True}

def unlink(db,request,data):
    pair=security.grant(db,request,data,'unlink_'+data.provider)
    if isinstance(pair,AuthFailure):return pair
    user,sid,row=pair
    links=identities.list_for_user(db, user['id'])
    linked=next((v for v in links if v['provider']==data.provider),None)
    if not linked:return failure(409,'PROVIDER_NOT_LINKED')
    usable_password=not user['password_hash'].startswith('!') and bool(user['email_verified_at'] or user['phone_verified_at'])
    if not usable_password and len(links)<=1:return failure(409,'LAST_LOGIN_METHOD')
    if data.provider=='apple':
        claims=proof(db,user,data.credential,'apple')
        if isinstance(claims,AuthFailure):return claims
        if claims['sub']!=linked['subject']:return failure(401,'SOCIAL_TOKEN_INVALID')
        error=social.revoke_apple(claims)
        if error:return error
    identities.delete_for_provider(db, SocialIdentity(user_id=user['id'], provider=data.provider))
    tx.consume(db,row);security.changed(db,user['id'],row['id']);enqueue(db,user,'provider_changed')
    accounts.overwrite_other_revocations(db, UserSession(revoked_at=sec.now(), user_id=user['id'], id=sid))
    return {'unlinked':True}

def delete(db,request,data,*, avatar_keys=None):
    # Serialize ownership creation/transfers with the final ownership check.
    accounts.lock_child_ownership(db)
    pair=security.grant(db,request,data,'delete_account')
    if isinstance(pair,AuthFailure):return pair
    user,sid,row=pair
    if accounts.find_owned_child(db, user['id']):
        return failure(409,'CHILD_OWNERSHIP_REQUIRED')
    apple=identities.apple_subject(db, user['id'])
    if apple:
        claims=proof(db,user,data.appleCredential,'apple')
        if isinstance(claims,AuthFailure):return claims
        if claims['sub']!=apple['subject']:return failure(401,'SOCIAL_TOKEN_INVALID')
        error=social.revoke_apple(claims)
        if error:return error
    # Existing database function enforces ownership again and anonymizes user data.
    accounts.anonymize_account(db, AccountUser(id=user['id']))
    identities.delete_for_account(db, SocialIdentity(user_id=user['id']))
    records.delete_for_account(db, AuthTransaction(user_id=user['id']))
    accounts.finish_account_deletion(db, AccountUser(deleted_at=sec.now(), id=user['id']))
    if avatar_keys is not None:
        from app.shared.avatar_refs import managed_key
        if key := managed_key(user.get('avatar_url'), 'account', user['id']):
            avatar_keys.append(key)
    return {'deleted':True}

def apple_event(db,data):
    from app.features.auth import simulation
    simulated=simulation.enabled()
    if not settings.apple_client_ids and not simulated:return failure(503,'SOCIAL_AUTH_NOT_CONFIGURED')
    try:
        if simulated:
            claims=simulation.decode(data.payload,'simulation-apple-event')
        else:
            key=social.keys('apple').get_signing_key_from_jwt(data.payload)
            claims=jwt.decode(data.payload,key.key,algorithms=['RS256'],issuer='https://appleid.apple.com',
                audience=settings.apple_client_ids,options={'require':['iss','aud','iat','jti','events']},leeway=30)
        event=claims['events']
        if isinstance(event,str):event=json.loads(event)
        if (not isinstance(claims['jti'],str) or not 1<=len(claims['jti'])<=255
                or not isinstance(event,dict) or not isinstance(event.get('sub'),str)
                or not 1<=len(event['sub'])<=255 or not isinstance(event.get('event_time'),(int,float))):
            raise ValueError()
        if (not isinstance(claims['iat'],(int,float)) or not math.isfinite(claims['iat'])
            or claims['iat']<sec.now().timestamp()-7*86400
            or not math.isfinite(event['event_time']) or event['event_time']>sec.now().timestamp()+30
            or event['event_time']<sec.now().timestamp()-7*86400):
            raise ValueError()
    except jwt.PyJWKClientConnectionError:return failure(503,'SOCIAL_PROVIDER_UNAVAILABLE')
    except (jwt.PyJWTError,ValueError,TypeError,KeyError):return failure(401,'SOCIAL_TOKEN_INVALID')
    if event.get('type') not in ('consent-revoked','account-deleted','email-enabled','email-disabled'):
        return {'received':True}
    user=identities.lock_apple_account(db, event['sub'])
    if not user:return {'received':True}
    digest=sec.secret_hash('apple-event:'+claims['jti'])
    if records.find_event(db, digest):
        return {'received':True}
    previous=records.latest_apple_event(db, user['id'])
    row,_=tx.create(db,'reauth',user_id=user['id'],minutes=8*1440,metadata={'appleEvent':event['type'],
        'eventTime':event['event_time'],'relayHash':sec.secret_hash(str(event.get('email','')).lower())})
    records.complete_apple_event(db, AuthTransaction(secret_hash=digest, consumed_at=sec.now(), id=row['id']))
    if (event['type'] in ('email-enabled','email-disabled') and
        (not previous or previous['metadata']['eventTime']<=event['event_time']) and
        str(user['email']).lower()==str(event.get('email','')).lower() and
        str(user['email']).endswith('@privaterelay.appleid.com')):
        accounts.set_email_verification(db, AccountUser(
            email_verified_at=sec.now() if event['type'] == 'email-enabled' else None,
            id=user['id'],
        ))
    if event['type'] in ('consent-revoked','account-deleted'):
        from datetime import datetime,timezone
        cutoff=datetime.fromtimestamp(event['event_time'],timezone.utc)
        if cutoff>sec.now()+timedelta(seconds=30):return failure(401,'SOCIAL_TOKEN_INVALID')
        accounts.revoke_older_sessions(db, UserSession(revoked_at=sec.now(), user_id=user['id'], created_at=cutoff))
        accounts.disable_revoked_devices(db, DeviceTokensForUser(user_id=user['id']))
        records.invalidate_older_for_account(db, AuthTransaction(invalidated_at=sec.now(), user_id=user['id'], created_at=cutoff))
    # Provider deletion is not permission to destroy child records or the app account.
    return {'received':True}
