"""SQL persistence for provider identities and challenge use."""

from app.features.auth.entities import (
    ExpiredSocialChallenges,
    SocialChallengeUse,
    SocialIdentity,
)

from app.features.auth.entities import (
    SocialChallengeUse,
    SocialIdentity,
)


def remember_challenge(db, entry: SocialChallengeUse):
    return db.execute(
        """
        INSERT INTO account.social_challenge_uses(token_hash,expires_at)
               VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING token_hash
        """,
        (entry.token_hash, entry.expires_at),
    ).fetchone()


def find_user_by_identity(db, provider, subject):
    return db.execute(
        """
        SELECT u.* FROM account.users u JOIN account.social_identities i ON i.user_id=u.id
               WHERE i.provider=%s AND i.subject=%s FOR UPDATE OF u
        """,
        (provider, subject),
    ).fetchone()


def insert(db, entry: SocialIdentity):
    db.execute(
        'INSERT INTO account.social_identities(provider,subject,user_id) VALUES (%s,%s,%s)',
        (entry.provider, entry.subject, entry.user_id),
    )


def identity_owner(db, provider, subject):
    return db.execute(
        'SELECT user_id FROM account.social_identities WHERE provider=%s AND subject=%s',
        (provider, subject),
    ).fetchone()


def provider_history(db, user_id):
    return db.execute('SELECT provider,created_at FROM account.social_identities WHERE user_id=%s', (user_id,)).fetchall()


def get_user_identity(db, provider, subject, user_id):
    return db.execute(
        'SELECT * FROM account.social_identities WHERE provider=%s AND subject=%s AND user_id=%s',
        (provider, subject, user_id),
    ).fetchone()


def identity_subject(db, user_id, provider):
    return db.execute(
        'SELECT subject FROM account.social_identities WHERE user_id=%s AND provider=%s',
        (user_id, provider),
    ).fetchone()


def list_for_user(db, user_id):
    return db.execute('SELECT * FROM account.social_identities WHERE user_id=%s', (user_id,)).fetchall()


def delete_for_provider(db, entry: SocialIdentity):
    db.execute('DELETE FROM account.social_identities WHERE user_id=%s AND provider=%s', (entry.user_id, entry.provider))


def apple_subject(db, user_id):
    return db.execute(
        "SELECT subject FROM account.social_identities WHERE user_id=%s AND provider='apple'",
        (user_id,),
    ).fetchone()


def delete_for_account(db, entry: SocialIdentity):
    db.execute('DELETE FROM account.social_identities WHERE user_id=%s', (entry.user_id,))


def lock_apple_account(db, subject):
    return db.execute(
        """
        SELECT u.* FROM account.users u JOIN account.social_identities i ON i.user_id=u.id
                WHERE i.provider='apple' AND i.subject=%s FOR UPDATE OF u
        """,
        (subject,),
    ).fetchone()


def remove_expired_challenges(db, entry: ExpiredSocialChallenges):
    db.execute('DELETE FROM account.social_challenge_uses WHERE expires_at < %s', (entry.expires_at,))


def backdate_for_account(db, entry: SocialIdentity):
    db.execute('UPDATE account.social_identities SET created_at=%s WHERE user_id=%s', (entry.created_at, entry.user_id))


def list_providers(db, user_id):
    rows = db.execute(
        "SELECT provider FROM account.social_identities WHERE user_id=%s ORDER BY provider",
        (user_id,),
    ).fetchall()
    return [row["provider"] for row in rows]
