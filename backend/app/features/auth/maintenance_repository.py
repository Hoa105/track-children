"""Retention queries for authentication records."""

from app.features.auth.entities import (
    AccountUser,
    AuthTransaction,
    DeletedAccountConsentRetention,
    ExpiredRefreshHistory,
    ExpiredSocialChallenges,
    KnownDeviceRetention,
    LegacyAuthCode,
    UserSession,
)


def transaction_time(db):
    return db.execute("SELECT now() AS value").fetchone()["value"]


def delete_legacy_codes(db, target: LegacyAuthCode | AuthTransaction):
    if isinstance(target, LegacyAuthCode):
        db.execute(
            "DELETE FROM account.auth_codes WHERE expires_at < %s::timestamptz - interval '1 day'",
            (target.expires_at,),
        )
    else:
        db.execute(
            """DELETE FROM account.auth_transactions
               WHERE purpose IN ('legacy_verify_contact','legacy_reset_password')
                 AND expires_at < %s::timestamptz - interval '1 day'""",
            (target.expires_at,),
        )


def delete_expired_sessions(db, target: UserSession):
    db.execute("DELETE FROM account.user_sessions WHERE expires_at <= %s", (target.expires_at,))


def delete_expired_social_challenges(db, target: ExpiredSocialChallenges):
    db.execute("DELETE FROM account.social_challenge_uses WHERE expires_at <= %s", (target.expires_at,))


def delete_expired_refresh_history(db, target: ExpiredRefreshHistory):
    db.execute("DELETE FROM account.auth_refresh_history WHERE expires_at <= %s", (target.expires_at,))


def prune_known_devices(db, target: KnownDeviceRetention):
    db.execute(
        """UPDATE account.users SET auth_known_devices=COALESCE((
               SELECT jsonb_agg(item ORDER BY (item->>'lastAuthenticatedAt')::timestamptz DESC)
               FROM jsonb_array_elements(auth_known_devices) item
               WHERE (item->>'lastAuthenticatedAt')::timestamptz>%s),'[]'::jsonb)
           WHERE auth_known_devices<>'[]'::jsonb AND EXISTS (
               SELECT 1 FROM jsonb_array_elements(auth_known_devices) old
               WHERE (old->>'lastAuthenticatedAt')::timestamptz<=%s)""",
        (target.cutoff, target.cutoff),
    )


def prune_deleted_account_consents(db, target: DeletedAccountConsentRetention):
    db.execute(
        """DELETE FROM account.auth_consent_receipts r USING account.users u
           WHERE r.user_id=u.id AND u.status='deleted' AND u.deleted_at IS NOT NULL
           AND u.deleted_at<=%s::timestamptz-interval '3 years'""",
        (target.as_of,),
    )


def clear_account_devices(db, target: AccountUser):
    db.execute(
        """UPDATE account.users SET auth_known_devices='[]'::jsonb
           WHERE status=%s AND auth_known_devices<>'[]'::jsonb""",
        (target.status,),
    )


def delete_old_transactions(db, cutoff: AuthTransaction):
    db.execute("DELETE FROM account.auth_transactions WHERE expires_at < %s", (cutoff.expires_at,))


def delete_old_notices_and_events(db, cutoff: AuthTransaction):
    db.execute(
        """DELETE FROM account.auth_transactions
           WHERE (metadata ? 'notice' OR metadata ? 'appleEvent') AND created_at<=%s""",
        (cutoff.created_at,),
    )
