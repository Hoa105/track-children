"""SQL for legacy verification before and after migration 025."""

from app.features.auth.entities import (
    AuthTransaction,
    LegacyAuthCode,
)


def is_compact(db):
    return db.execute(
        """
        SELECT EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_schema='account' AND table_name='auth_transactions'
                AND column_name='admin_user_id') AS compact
        """,
    ).fetchone()


def insert_compact_code(db, entry: AuthTransaction):
    return db.execute(
        """
        INSERT INTO account.auth_transactions
                    (id,user_id,purpose,channel,target,code_hash,expires_at,secret_hash,metadata)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'{"legacyCode":true}'::jsonb) RETURNING *
        """,
        (
            entry.id,
            entry.user_id,
            entry.purpose,
            entry.channel,
            entry.target,
            entry.code_hash,
            entry.expires_at,
            entry.secret_hash,
        ),
    ).fetchone()


def insert_legacy_code(db, entry: LegacyAuthCode):
    return db.execute(
        """
        INSERT INTO account.auth_codes
                (id,user_id,purpose,channel,target,code_hash,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (
            entry.id,
            entry.user_id,
            entry.purpose,
            entry.channel,
            entry.target,
            entry.code_hash,
            entry.expires_at,
        ),
    ).fetchone()


def recent_codes(db, entry: AuthTransaction | LegacyAuthCode, cutoff):
    return db.execute(
        f"""SELECT count(*) AS total,
              count(*) FILTER (WHERE target=%s) AS contact,
              max(created_at) FILTER (WHERE target=%s) AS latest
            FROM {entry.table} WHERE purpose=%s AND created_at > %s""",
        (entry.target, entry.target, entry.purpose, cutoff),
    ).fetchone()


def consume_previous(db, entry: AuthTransaction | LegacyAuthCode):
    db.execute(
        f"""UPDATE {entry.table} SET consumed_at=%s
            WHERE user_id=%s AND purpose=%s AND consumed_at IS NULL""",
        (entry.consumed_at, entry.user_id, entry.purpose),
    )


def lock_code(db, entry: AuthTransaction | LegacyAuthCode):
    return db.execute(
        f"""SELECT * FROM {entry.table}
            WHERE id=%s AND user_id=%s AND purpose=%s FOR UPDATE""",
        (entry.id, entry.user_id, entry.purpose),
    ).fetchone()


def increment_attempts(db, entry: AuthTransaction | LegacyAuthCode):
    db.execute(f"UPDATE {entry.table} SET attempt_count=attempt_count+1 WHERE id=%s", (entry.id,))


def verify_and_consume(db, entry: AuthTransaction | LegacyAuthCode):
    db.execute(
        f"UPDATE {entry.table} SET verified_at=%s,consumed_at=%s WHERE id=%s",
        (entry.verified_at, entry.consumed_at, entry.id),
    )
