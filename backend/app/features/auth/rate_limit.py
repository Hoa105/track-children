"""Authentication rate limit policy for SQLite and PostgreSQL counters."""

from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import sqlite3
import time

import psycopg

from app.core.config import settings
from app.core.database import transaction
from app.core.security import secret_hash
from app.features.auth import rate_limit_repository as repository
from app.features.auth.entities import AuthTransaction, LimiterTransactions
from app.features.auth.rate_limit_entities import ExpiredRateLimitCounters, RateLimitCounter


def connection():
    path = Path(settings.auth_rate_limit_path) if settings.auth_rate_limit_path else (
        Path(__file__).resolve().parents[3] / '.runtime' / 'auth-rate-limits.sqlite3'
    )
    return repository.sqlite_transaction(path)


def consume(key, limit, seconds, *, repo=repository):
    if settings.auth_rate_limit_backend == 'postgres':
        return postgres_consume(key, limit, seconds, repo=repo)
    now = time.time()
    with connection() as db:
        repo.sqlite_purge(db, ExpiredRateLimitCounters(now))
        attempts, reset = repo.sqlite_increment(db, RateLimitCounter(key, resets_at=now + seconds))
        return max(1, math.ceil(reset - now)) if attempts > limit else None


def clear(key, *, repo=repository):
    if settings.auth_rate_limit_backend == 'postgres':
        return postgres_clear(key, repo=repo)
    with connection() as db:
        repo.sqlite_clear(db, RateLimitCounter(key))


def purge(*, repo=repository):
    if settings.auth_rate_limit_backend == 'postgres':
        with transaction() as db:
            repo.postgres_purge(db, LimiterTransactions())
        return
    with connection() as db:
        repo.sqlite_purge(db, ExpiredRateLimitCounters(time.time()))


def postgres_consume(key, limit, seconds, *, repo=repository):
    now = datetime.fromtimestamp(time.time(), timezone.utc)
    entry = AuthTransaction(
        purpose='reauth', secret_hash=secret_hash('limiter:' + key),
        metadata={'limiter': True, 'count': 1}, created_at=now,
        expires_at=now + timedelta(seconds=seconds),
    )
    try:
        with transaction() as db:
            row = repo.postgres_increment(db, entry, now, limit + 1)
        return max(1, math.ceil((row['expires_at'] - now).total_seconds())) if row['metadata']['count'] > limit else None
    except psycopg.Error:
        raise sqlite3.OperationalError('Shared limiter unavailable') from None


def postgres_clear(key, *, repo=repository):
    entry = AuthTransaction(secret_hash=secret_hash('limiter:' + key))
    try:
        with transaction() as db:
            repo.postgres_clear(db, entry)
    except psycopg.Error:
        raise sqlite3.OperationalError('Shared limiter unavailable') from None
