"""Storage for fixed-window limiter counters in SQLite or PostgreSQL."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
from typing import ClassVar

from psycopg.types.json import Jsonb

from app.features.auth.entities import AuthTransaction


@dataclass(frozen=True, slots=True)
class RateLimitCounter:
    table: ClassVar[str] = "counters"
    primary_key: ClassVar[tuple[str, ...]] = ("key",)

    key: str = field(repr=False)
    attempts: int = 1
    resets_at: float | None = None


@contextmanager
def sqlite_transaction(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        try:
            db.execute("""CREATE TABLE IF NOT EXISTS counters
                (key TEXT PRIMARY KEY, attempts INTEGER NOT NULL, resets_at REAL NOT NULL)""")
            db.execute('CREATE INDEX IF NOT EXISTS counters_expiry ON counters(resets_at)')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
    finally:
        db.close()


def sqlite_purge(db, cutoff):
    db.execute('DELETE FROM counters WHERE resets_at <= ?', (cutoff,))


def sqlite_increment(db, entry: RateLimitCounter):
    db.execute(
        """INSERT INTO counters(key,attempts,resets_at) VALUES (?,?,?)
           ON CONFLICT(key) DO UPDATE SET attempts=attempts+1""",
        (entry.key, entry.attempts, entry.resets_at),
    )
    return db.execute('SELECT attempts,resets_at FROM counters WHERE key=?', (entry.key,)).fetchone()


def sqlite_clear(db, entry: RateLimitCounter):
    db.execute('DELETE FROM counters WHERE key=?', (entry.key,))


def postgres_purge(db):
    db.execute("DELETE FROM account.auth_transactions WHERE metadata->>'limiter'='true' AND expires_at<=now()")


def postgres_increment(db, entry: AuthTransaction, now, max_count):
    return db.execute(
        """INSERT INTO account.auth_transactions(purpose,secret_hash,metadata,expires_at,created_at)
           VALUES (%s,%s,%s,%s,%s) ON CONFLICT(secret_hash) DO UPDATE SET
           metadata=CASE WHEN account.auth_transactions.expires_at<=%s THEN EXCLUDED.metadata
             ELSE jsonb_set(account.auth_transactions.metadata,'{count}',
                            to_jsonb(LEAST((account.auth_transactions.metadata->>'count')::int+1,%s))) END,
           expires_at=CASE WHEN account.auth_transactions.expires_at<=%s
             THEN EXCLUDED.expires_at ELSE account.auth_transactions.expires_at END
           RETURNING metadata,expires_at""",
        (entry.purpose, entry.secret_hash, Jsonb(entry.metadata), entry.expires_at,
         entry.created_at, now, max_count, now),
    ).fetchone()


def postgres_clear(db, entry: AuthTransaction):
    db.execute(
        "DELETE FROM account.auth_transactions WHERE secret_hash=%s AND metadata->>'limiter'='true'",
        (entry.secret_hash,),
    )
