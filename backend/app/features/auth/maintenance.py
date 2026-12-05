"""Run periodically with python -m app.features.auth.maintenance."""

from datetime import timedelta

from app.core import security
from app.core.config import settings
from app.core.database import transaction
from app.features.auth import code_storage, maintenance_repository, rate_limit
from app.features.auth.entities import (
    AccountUser,
    AuthTransaction,
    DeletedAccountConsentRetention,
    ExpiredRefreshHistory,
    ExpiredSocialChallenges,
    KnownDeviceRetention,
    UserSession,
)


def main(*, repository=maintenance_repository):
    if settings.auth_v2_enabled:
        from app.features.auth.recovery import process_pending
        from app.features.auth.notices import process_pending as send_notices

        process_pending(limit=5)
        send_notices(limit=5)

    with transaction() as db:
        as_of = repository.transaction_time(db)
        repository.delete_legacy_codes(db, code_storage.verification_record(db, expires_at=as_of))
        repository.delete_expired_sessions(db, UserSession(expires_at=as_of))
        repository.delete_expired_social_challenges(db, ExpiredSocialChallenges(as_of))
        if settings.auth_v2_enabled:
            repository.delete_expired_refresh_history(db, ExpiredRefreshHistory(as_of))
            repository.prune_known_devices(db, KnownDeviceRetention(security.now() - timedelta(days=90)))
            repository.prune_deleted_account_consents(db, DeletedAccountConsentRetention(security.now()))
            repository.clear_account_devices(db, AccountUser(status="deleted"))
            repository.delete_old_transactions(
                db,
                AuthTransaction(
                    expires_at=security.now()
                    - timedelta(hours=max(24, settings.auth_recovery_security_hours)),
                ),
            )
            repository.delete_old_notices_and_events(
                db, AuthTransaction(created_at=security.now() - timedelta(days=8))
            )
    rate_limit.purge()
    print("Expired auth artifacts removed.")


if __name__ == "__main__":
    main()
