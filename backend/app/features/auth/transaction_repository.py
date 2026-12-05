"""SQL persistence for authentication transactions and consent."""

from app.features.auth.entities import (
    AuthConsentReceipt,
    AuthTransaction,
)

from psycopg.types.json import Jsonb


def insert_consent(db, entry: AuthConsentReceipt):
    db.execute(
        """
        INSERT INTO account.auth_consent_receipts(user_id,transaction_id,documents)
                          VALUES (%s,%s,%s)
        """,
        (entry.user_id, entry.transaction_id, Jsonb(entry.documents)),
    )


def insert_transaction(db, entry: AuthTransaction):
    return db.execute(
        """
        INSERT INTO account.auth_transactions
                (purpose,user_id,session_id,target,channel,secret_hash,metadata,expires_at,created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (
            entry.purpose,
            entry.user_id,
            entry.session_id,
            entry.target,
            entry.channel,
            entry.secret_hash,
            Jsonb(entry.metadata),
            entry.expires_at,
            entry.created_at,
        ),
    ).fetchone()


def lock_transaction(db, transaction_id):
    return db.execute(
        "SELECT * FROM account.auth_transactions WHERE id=%s FOR UPDATE", (transaction_id,)
    ).fetchone()


def consume(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET consumed_at=%s WHERE id=%s", (entry.consumed_at, entry.id)
    )


def complete(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET metadata=%s,consumed_at=%s WHERE id=%s",
        (Jsonb(entry.metadata), entry.consumed_at, entry.id),
    )


def set_delivery_code(db, entry: AuthTransaction):
    return db.execute(
        """
        UPDATE account.auth_transactions SET code_hash=%s,attempt_count=0,
                verified_at=NULL,metadata=metadata-'verifiedCodeHash',expires_at=%s,resend_at=%s WHERE id=%s RETURNING *
        """,
        (entry.code_hash, entry.expires_at, entry.resend_at, entry.id),
    ).fetchone()


def record_failed_code(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET attempt_count=attempt_count+1,metadata=%s WHERE id=%s",
        (Jsonb(entry.metadata), entry.id),
    )


def verify_code(db, entry: AuthTransaction):
    return db.execute(
        """
        UPDATE account.auth_transactions SET verified_at=%s,code_hash=NULL,
               metadata=%s,expires_at=%s WHERE id=%s RETURNING *
        """,
        (entry.verified_at, Jsonb(entry.metadata), entry.expires_at, entry.id),
    ).fetchone()


def invalidate_other(db, entry: AuthTransaction):
    db.execute(
        """
        UPDATE account.auth_transactions SET invalidated_at=%s
                WHERE user_id=%s AND consumed_at IS NULL AND invalidated_at IS NULL
                AND (%s::uuid IS NULL OR id<>%s::uuid)
        """,
        (entry.invalidated_at, entry.user_id, entry.id, entry.id),
    )


def invalidate_other_signups(db, entry: AuthTransaction):
    db.execute(
        """
        UPDATE account.auth_transactions SET invalidated_at=%s
                  WHERE purpose='phone_signup' AND target=%s AND id<>%s
                  AND consumed_at IS NULL AND invalidated_at IS NULL
        """,
        (entry.invalidated_at, entry.target, entry.id),
    )


def transaction_target(db, transaction_id):
    return db.execute(
        "SELECT target FROM account.auth_transactions WHERE id=%s", (transaction_id,)
    ).fetchone()


def merge_metadata(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET metadata=metadata || %s WHERE id=%s",
        (Jsonb(entry.metadata), entry.id),
    )


def latest_security_change(db, user_id):
    return db.execute(
        """
        SELECT max(consumed_at) AS latest FROM account.auth_transactions
                WHERE user_id=%s AND purpose IN ('change_email','change_phone') AND consumed_at IS NOT NULL
                AND verified_at IS NOT NULL AND metadata->>'applied'='true'
        """,
        (user_id,),
    ).fetchone()


def recovery_metadata_since(db, user_id, cutoff):
    return db.execute(
        """
        SELECT metadata FROM account.auth_transactions WHERE purpose='password_reset'
               AND user_id=%s AND created_at >= %s
        """,
        (user_id, cutoff),
    ).fetchall()


def set_recovery_code(db, entry: AuthTransaction):
    return db.execute(
        """
        UPDATE account.auth_transactions SET code_hash=%s,resend_at=%s
               WHERE id=%s RETURNING *
        """,
        (entry.code_hash, entry.resend_at, entry.id),
    ).fetchone()


def transaction_owner(db, transaction_id):
    return db.execute(
        "SELECT user_id FROM account.auth_transactions WHERE id=%s", (transaction_id,)
    ).fetchone()


def try_lock_transaction(db, transaction_id):
    return db.execute(
        "SELECT * FROM account.auth_transactions WHERE id=%s FOR UPDATE SKIP LOCKED", (transaction_id,)
    ).fetchone()


def set_recovery_delivery(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET metadata=jsonb_set(metadata,'{delivery}',%s) WHERE id=%s",
        (Jsonb(entry.metadata), entry.id),
    )


def extend_expiry(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET expires_at=%s WHERE id=%s", (entry.expires_at, entry.id)
    )


def invalidate_older_recoveries(db, entry: AuthTransaction):
    db.execute(
        """
        UPDATE account.auth_transactions SET invalidated_at=%s
                       WHERE purpose='password_reset' AND target=%s AND id<>%s
                       AND created_at<=%s
                       AND verified_at IS NULL AND consumed_at IS NULL AND invalidated_at IS NULL
        """,
        (entry.invalidated_at, entry.target, entry.id, entry.created_at),
    )


def pending_recovery_jobs(db, now, limit):
    return db.execute(
        """
        SELECT id FROM account.auth_transactions
                    WHERE purpose='password_reset' AND metadata->'delivery'->>'state'='pending'
                    AND (metadata->'delivery'->>'nextAttemptAt')::timestamptz<=%s
                    ORDER BY created_at LIMIT %s
        """,
        (now, limit),
    ).fetchall()


def replace_metadata(db, entry: AuthTransaction):
    return db.execute(
        "UPDATE account.auth_transactions SET metadata=%s WHERE id=%s RETURNING *",
        (Jsonb(entry.metadata), entry.id),
    ).fetchone()


def latest_relay_event(db, user_id, target_hash):
    return db.execute(
        """
        SELECT metadata FROM account.auth_transactions WHERE user_id=%s
                AND metadata->>'appleEvent' IN ('email-enabled','email-disabled')
                AND metadata->>'relayHash'=%s ORDER BY (metadata->>'eventTime')::numeric DESC LIMIT 1
        """,
        (user_id, target_hash),
    ).fetchone()


def recent_notice_count(db, user_id, cutoff):
    return db.execute(
        """
        SELECT count(*) AS n FROM account.auth_transactions WHERE user_id=%s
                AND metadata ? 'notice' AND created_at>%s
        """,
        (user_id, cutoff),
    ).fetchone()


def next_notice(db, now, retry_at):
    return db.execute(
        """
        SELECT * FROM account.auth_transactions
                        WHERE metadata->'notice'->>'state'='pending' AND expires_at>%s
                        AND (metadata->'notice'->>'nextAttemptAt')::timestamptz<=%s
                        ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1
        """,
        (now, retry_at),
    ).fetchone()


def set_notice(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET metadata=jsonb_set(metadata,'{notice}',%s) WHERE id=%s",
        (Jsonb(entry.metadata), entry.id),
    )


def delete_for_account(db, entry: AuthTransaction):
    db.execute("DELETE FROM account.auth_transactions WHERE user_id=%s", (entry.user_id,))


def find_event(db, secret_hash):
    return db.execute(
        "SELECT 1 FROM account.auth_transactions WHERE secret_hash=%s", (secret_hash,)
    ).fetchone()


def latest_apple_event(db, user_id):
    return db.execute(
        "SELECT metadata FROM account.auth_transactions WHERE user_id=%s AND metadata ? 'appleEvent' ORDER BY (metadata->>'eventTime')::numeric DESC LIMIT 1",
        (user_id,),
    ).fetchone()


def complete_apple_event(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET secret_hash=%s,consumed_at=%s WHERE id=%s",
        (entry.secret_hash, entry.consumed_at, entry.id),
    )


def invalidate_older_for_account(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET invalidated_at=%s WHERE user_id=%s AND consumed_at IS NULL AND created_at<=%s",
        (entry.invalidated_at, entry.user_id, entry.created_at),
    )


def clear_recovery_failures(db, entry: AuthTransaction):
    db.execute(
        "UPDATE account.auth_transactions SET metadata=metadata-'failureTimes' WHERE user_id=%s AND purpose='password_reset'",
        (entry.user_id,),
    )


def invalidate_signup(db, entry: AuthTransaction):
    db.execute("UPDATE account.auth_transactions SET invalidated_at=now() WHERE id=%s", (entry.id,))
