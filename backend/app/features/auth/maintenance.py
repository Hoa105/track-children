"""Run periodically with python -m app.features.auth.maintenance."""

from datetime import timedelta

from app.core import security
from app.core.config import settings
from app.core.database import transaction
from app.features.auth import code_storage, maintenance_repository, rate_limit
from app.features.auth.entities import AuthTransaction
from app.features.auth.maintenance_repository import DeletedAccountConsentRetention, KnownDeviceRetention


def main(*, repository=maintenance_repository):
    if settings.auth_v2_enabled:
        from app.features.auth.recovery import process_pending
        from app.features.auth.notices import process_pending as send_notices

        process_pending(limit=5)
        send_notices(limit=5)

    with transaction() as db:
        table, _ = code_storage.storage(db)
        repository.delete_legacy_codes(db, table)
        repository.delete_expired_sessions(db)
        repository.delete_expired_social_challenges(db)
        if settings.auth_v2_enabled:
            repository.delete_expired_refresh_history(db)
            repository.prune_known_devices(db, KnownDeviceRetention(security.now()-timedelta(days=90)))
            repository.prune_deleted_account_consents(db, DeletedAccountConsentRetention(security.now()))
            repository.clear_deleted_account_devices(db)
            repository.delete_old_transactions(db, AuthTransaction(
                expires_at=security.now()-timedelta(hours=max(24,settings.auth_recovery_security_hours)),
            ))
            repository.delete_old_notices_and_events(db, AuthTransaction(created_at=security.now()-timedelta(days=8)))
    rate_limit.purge()
    print("Expired auth artifacts removed.")


if __name__ == "__main__":
    main()
