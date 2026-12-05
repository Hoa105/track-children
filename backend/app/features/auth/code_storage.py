"""Legacy OTP compatibility during the 025 cutover; never cache schema state."""
import secrets
from app.core import security as sec

from app.features.auth import legacy_code_repository as legacy
from app.features.auth.entities import (
    AuthTransaction,
    LegacyAuthCode,
)


def storage(db):
    compact = legacy.is_compact(db)['compact']
    return ('account.auth_transactions', 'legacy_verify_contact') if compact else ('account.auth_codes', 'verify_contact')


def verification_record(db, **values) -> AuthTransaction | LegacyAuthCode:
    table, purpose = storage(db)
    entity = AuthTransaction if table == AuthTransaction.table else LegacyAuthCode
    return entity(purpose=purpose, **values)


def insert(db, user_id, channel, target, code_id, code_hash, expires_at):
    table, purpose = storage(db)
    if table == AuthTransaction.table:
        return legacy.insert_compact_code(db, AuthTransaction(
                   id=code_id,
                   user_id=user_id,
                   purpose=purpose,
                   channel=channel,
                   target=target,
                   code_hash=code_hash,
                   expires_at=expires_at,
                   secret_hash=sec.secret_hash(secrets.token_urlsafe(48)),
               ))
    return legacy.insert_legacy_code(db, LegacyAuthCode(
               id=code_id,
               user_id=user_id,
               purpose=purpose,
               channel=channel,
               target=target,
               code_hash=code_hash,
               expires_at=expires_at,
           ))
