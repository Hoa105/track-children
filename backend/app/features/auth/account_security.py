"""Password/reauth changes; always lock user before session/transaction rows."""
from datetime import timedelta
import secrets
import psycopg
from app.core import security as sec
from app.features.auth import transactions as tx, social
from app.features.auth.dependencies import token_identity, current_user
from app.core.config import settings
from app.features.auth.errors import AuthFailure, failure
from app.features.auth.notices import enqueue

from app.features.auth import repository as accounts
from app.features.auth import identity_repository as identities
from app.features.auth import transaction_repository as records
from app.features.auth.entities import (
    AccountUser,
    AuthTransaction,
    UserSession,
    VerifiedContact,
)
from app.features.notifications.entities import DeviceTokensForUser


def fresh_provider(claims):
    issued=claims.get('iat')
    return isinstance(issued,(int,float)) and 0 <= sec.now().timestamp()-issued <= 600


def security_state(db, request, *, account_repository=accounts, identity_repository=identities):
    from app.features.auth.service import public_user

    user = current_user(request, db)
    if isinstance(user, AuthFailure):
        return user
    providers = identity_repository.list_providers(db, user['id'])
    verified = bool(user['email_verified_at'] or user['phone_verified_at'])
    state = public_user(user)
    state.update(
        providers=providers,
        actions={
            'changePassword': state['hasPassword'],
            'setPassword': not state['hasPassword'] and bool(providers) and verified,
            'changeEmail': True, 'changePhone': True, 'deleteAccount': True,
            'linkProvider': True, 'unlinkProvider': True,
        },
        requiresIdentifierVerification=not verified,
        ownedChildren=account_repository.owned_child_count(db, user['id']),
    )
    return state


def lock_user(db,request):
    identity = token_identity(request,settings.auth_audience)
    if isinstance(identity,AuthFailure):
        return identity
    user = accounts.lock_account(db, identity[0])
    checked = current_user(request,db,identity=identity)
    return checked if isinstance(checked,AuthFailure) else (user,identity[1])


def revoke_all(db,user_id):
    accounts.revoke_account_sessions(db, UserSession(revoked_at=sec.now(), user_id=user_id))
    accounts.disable_user_devices(db, DeviceTokensForUser(user_id=user_id))


def changed(db,user_id,except_tx=None):
    tx.invalidate_other(db,user_id,except_tx)


def change_password(db,request,data):
    from app.features.auth.service import new_session,public_user
    pair = lock_user(db,request)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid = pair
    if not (user['email_verified_at'] or user['phone_verified_at']):
        return failure(403,'VERIFIED_IDENTIFIER_REQUIRED')
    error = tx.quota('reauth:'+str(user['id']),10,900)
    if error:
        return error
    if not sec.verify_password(data.currentPassword,user['password_hash']):
        return failure(401,'CURRENT_PASSWORD_INVALID')
    if sec.verify_password(data.newPassword,user['password_hash']):
        return failure(422,'PASSWORD_UNCHANGED')
    session = accounts.lock_user_session(db, sid)
    previous=user.copy()
    user = accounts.replace_password(db, AccountUser(
               password_hash=sec.password_hasher.hash(data.newPassword),
               password_changed_at=sec.now(),
               id=user['id'],
           ))
    revoke_all(db,user['id'])
    changed(db,user['id'])
    enqueue(db,previous,'password_changed')
    result = new_session(db,user,data.device,session['remember_me'])
    return {**result,'user':public_user(user)}


def reauth(db,request,data,ip):
    pair = lock_user(db,request)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid = pair
    if data.action not in ('change_email','change_phone','set_password') and not (user['email_verified_at'] or user['phone_verified_at']):
        return failure(403,'VERIFIED_IDENTIFIER_REQUIRED')
    error = tx.quota('reauth:'+str(user['id']),10,900) or tx.quota('reauth-ip:'+ip,30,900)
    if error:
        return error
    if data.currentPassword is not None:
        if not sec.verify_password(data.currentPassword,user['password_hash']):
            return failure(401,'CURRENT_PASSWORD_INVALID')
        method = 'password'
    else:
        claims = social.verify_identity(data.providerCredential)
        if isinstance(claims,AuthFailure):
            return claims
        if not fresh_provider(claims):
            return failure(401,'SOCIAL_REAUTH_REQUIRED')
        provider = data.providerCredential.provider
        linked = identities.identity_owner(db, provider, claims['sub'])
        if not linked or linked['user_id'] != user['id']:
            return failure(401,'SOCIAL_TOKEN_INVALID')
        from app.features.auth.flows import consume_apple_challenge
        error = consume_apple_challenge(db,data.providerCredential)
        if error:
            return error
        method = provider
    row,token = tx.create(db,'reauth',user_id=user['id'],session_id=sid,target=data.target,
                          metadata={'action':data.action,'method':method})
    return tx.ticket(row,token)


def grant(db,request,data,action):
    pair = lock_user(db,request)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid = pair
    row = tx.load(db,data,'reauth')
    if isinstance(row,AuthFailure):
        return row
    if row['user_id'] != user['id'] or row['session_id'] != sid or row['metadata'].get('action') != action:
        return failure(401,'TRANSACTION_INVALID')
    return user,sid,row


def setup_password(db,request,data):
    from app.features.auth.service import public_user,new_session
    pair = grant(db,request,data,'set_password')
    if isinstance(pair,AuthFailure):
        return pair
    user,sid,row = pair
    if not str(user['password_hash']).startswith('!social') or row['metadata'].get('method') not in ('google','apple'):
        return failure(409,'PASSWORD_SETUP_NOT_ALLOWED')
    if not (user['email_verified_at'] or user['phone_verified_at']):
        return failure(403,'VERIFIED_IDENTIFIER_REQUIRED')
    session = accounts.get_user_session(db, sid)
    user = accounts.replace_password(db, AccountUser(
               password_hash=sec.password_hasher.hash(data.newPassword),
               password_changed_at=sec.now(),
               id=user['id'],
           ))
    tx.consume(db,row)
    records.merge_metadata(db, AuthTransaction(metadata={'applied': True}, id=row['id']))
    changed(db,user['id'],row['id'])
    revoke_all(db,user['id'])
    enqueue(db,user,'password_changed')
    return {**new_session(db,user,data.device,session['remember_me']),'user':public_user(user)}


def identifier_start(db,request,data,action,ip):
    pair = grant(db,request,data,action)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid,proof = pair
    row,token = tx.create(db,action,user_id=user['id'],session_id=sid,target=proof['target'],
                          channel='email' if action=='change_email' else 'sms')
    result = tx.send(db,row,token,ip)
    if isinstance(result,AuthFailure):
        tx.consume(db,row)
        return result
    tx.consume(db,proof)
    return result


def identifier_commit(db,request,data,action):
    from app.features.auth.service import public_user,token_result
    pair = lock_user(db,request)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid = pair
    row = tx.load(db,data,action)
    if isinstance(row,AuthFailure):
        return row
    if row['user_id'] != user['id'] or row['session_id'] != sid:
        return failure(401,'TRANSACTION_INVALID')
    row = tx.verify(db,row,data.code)
    if isinstance(row,AuthFailure):
        return row
    field = 'email' if action=='change_email' else 'phone'
    previous=user.copy()
    # Server-selected identifier, never an interpolated request field.
    try:
        with db.transaction():
            user = accounts.update_verified_contact(db, VerifiedContact(value=row['target'], verified_at=sec.now(), user_id=user['id']), field)
    except psycopg.errors.UniqueViolation:
        tx.consume(db,row)
        return failure(409,'ACCOUNT_CONFLICT')
    tx.consume(db,row)
    records.merge_metadata(db, AuthTransaction(metadata={'applied': True}, id=row['id']))
    changed(db,user['id'],row['id'])
    enqueue(db,previous,'identifier_changed')
    accounts.revoke_other_sessions(db, UserSession(revoked_at=sec.now(), user_id=user['id'], id=sid))
    raw = secrets.token_urlsafe(48)
    session = accounts.rotate_user_session(db, UserSession(refresh_token_hash=sec.secret_hash(raw), id=sid))
    return {**token_result(session,raw),'user':public_user(user)}


def identifier_resend(db,request,data,action,ip):
    pair=lock_user(db,request)
    if isinstance(pair,AuthFailure):
        return pair
    user,sid=pair
    row=tx.load(db,data,action,allow_expired=True)
    if isinstance(row,AuthFailure):
        return row
    if row['user_id']!=user['id'] or row['session_id']!=sid or row['verified_at']:
        return failure(401,'TRANSACTION_INVALID')
    return tx.send(db,row,data.transactionToken,ip)
