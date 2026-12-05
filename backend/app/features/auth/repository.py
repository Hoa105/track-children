"""SQL persistence for auth. Callers own transactions and lock ordering."""

from app.features.auth.entities import (
    AccountUser,
    AuthRefreshHistory,
    DataDeletionRequest,
    UserSession,
    VerifiedContact,
)

from psycopg.types.json import Jsonb
from app.features.notifications.entities import (
    DeviceTokensForSession,
    DeviceTokensForUser,
)


from app.features.auth.admin.repository import (
    find_access_identity as find_admin_access_identity,
    find_permission as find_admin_permission,
)


def find_access_identity(db, parameters):
    return db.execute(
        """SELECT u.*,s.expires_at AS session_expiry,s.revoked_at AS session_revoked
        FROM account.users u JOIN account.user_sessions s ON s.user_id=u.id
        WHERE u.id=%s AND s.id=%s""",
        parameters,
    ).fetchone()


def create_session(db, entry: UserSession):
    return db.execute(
        """INSERT INTO account.user_sessions
        (user_id,refresh_token_hash,platform,expires_at,created_at,remember_me)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            entry.user_id,
            entry.refresh_token_hash,
            entry.platform,
            entry.expires_at,
            entry.created_at,
            entry.remember_me,
        ),
    ).fetchone()


def record_successful_login(db, entry: AccountUser):
    return db.execute(
        "UPDATE account.users SET last_login_at=%s,failed_login_attempts=0,locked_until=NULL WHERE id=%s",
        (entry.last_login_at, entry.id),
    )


def revoke_session(db, entry: UserSession):
    return db.execute(
        "UPDATE account.user_sessions SET revoked_at=COALESCE(revoked_at,%s) WHERE id=%s",
        (entry.revoked_at, entry.id),
    )


def disable_session_devices(db, target: DeviceTokensForSession):
    return db.execute(
        "UPDATE account.device_tokens SET is_active=false WHERE session_id=%s",
        (target.session_id,),
    )


def lock_user_by_email(db, parameters):
    return db.execute("SELECT * FROM account.users WHERE email=%s FOR UPDATE", parameters).fetchone()


def reset_login_attempts(db, entry: AccountUser):
    return db.execute(
        "UPDATE account.users SET failed_login_attempts=0,locked_until=NULL WHERE id=%s",
        (entry.id,),
    )


def find_session_reference(db, parameters):
    return db.execute(
        "SELECT user_id,id FROM account.user_sessions WHERE refresh_token_hash=%s",
        parameters,
    ).fetchone()


def activate_user(db, entry: AccountUser):
    return db.execute(
        "UPDATE account.users SET status='active' WHERE id=%s RETURNING *", (entry.id,)
    ).fetchone()


def lock_deletion_request(db, parameters):
    return db.execute(
        "SELECT * FROM account.data_deletion_requests WHERE user_id=%s AND status IN ('pending','processing') FOR UPDATE",
        parameters,
    ).fetchone()


def cancel_deletion_request(db, entry: DataDeletionRequest):
    return db.execute(
        "UPDATE account.data_deletion_requests SET status='cancelled',cancelled_at=%s WHERE id=%s",
        (entry.cancelled_at, entry.id),
    )


def record_failed_login(db, entry: AccountUser):
    return db.execute(
        "UPDATE account.users SET failed_login_attempts=%s,locked_until=%s WHERE id=%s",
        (entry.failed_login_attempts, entry.locked_until, entry.id),
    )


def lock_user_by_phone(db, parameters):
    return db.execute("SELECT * FROM account.users WHERE phone=%s FOR UPDATE", parameters).fetchone()


def session_owner(db, session_id):
    return db.execute("SELECT user_id FROM account.user_sessions WHERE id=%s", (session_id,)).fetchone()


def user_status(db, user_id):
    return db.execute("SELECT status FROM account.users WHERE id=%s", (user_id,)).fetchone()


def lock_known_devices(db, user_id):
    return db.execute(
        "SELECT auth_known_devices FROM account.users WHERE id=%s FOR UPDATE", (user_id,)
    ).fetchone()


def save_known_devices(db, entry: AccountUser):
    db.execute(
        "UPDATE account.users SET auth_known_devices=%s WHERE id=%s",
        (Jsonb(entry.auth_known_devices), entry.id),
    )


def lock_operation(db, key):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (key,))


def find_id_by_phone(db, phone):
    return db.execute("SELECT id FROM account.users WHERE phone=%s", (phone,)).fetchone()


def insert_verified_phone_user(db, entry: AccountUser):
    return db.execute(
        """
        INSERT INTO account.users
                      (phone,password_hash,display_name,default_relationship,status,consented_at,phone_verified_at)
                      VALUES (%s,%s,%s,%s,'active',%s,%s) RETURNING *
        """,
        (
            entry.phone,
            entry.password_hash,
            entry.display_name,
            entry.default_relationship,
            entry.consented_at,
            entry.phone_verified_at,
        ),
    ).fetchone()


def find_id_by_email(db, email):
    return db.execute("SELECT id FROM account.users WHERE email=%s", (email,)).fetchone()


def insert_social_user(db, entry: AccountUser):
    return db.execute(
        """
        INSERT INTO account.users
                       (email,password_hash,display_name,default_relationship,status,consented_at,email_verified_at)
                       VALUES (%s,'!social',%s,%s,'active',%s,%s) RETURNING *
        """,
        (
            entry.email,
            entry.display_name,
            entry.default_relationship,
            entry.consented_at,
            entry.email_verified_at,
        ),
    ).fetchone()


def lock_account(db, user_id):
    return db.execute("SELECT * FROM account.users WHERE id=%s FOR UPDATE", (user_id,)).fetchone()


def revoke_account_sessions(db, entry: UserSession):
    db.execute(
        "UPDATE account.user_sessions SET revoked_at=COALESCE(revoked_at,%s) WHERE user_id=%s",
        (entry.revoked_at, entry.user_id),
    )


def disable_user_devices(db, entry: DeviceTokensForUser):
    db.execute("UPDATE account.device_tokens SET is_active=false WHERE user_id=%s", (entry.user_id,))


def lock_user_session(db, session_id):
    return db.execute(
        "SELECT * FROM account.user_sessions WHERE id=%s FOR UPDATE", (session_id,)
    ).fetchone()


def replace_password(db, entry: AccountUser):
    return db.execute(
        "UPDATE account.users SET password_hash=%s,password_changed_at=%s WHERE id=%s RETURNING *",
        (entry.password_hash, entry.password_changed_at, entry.id),
    ).fetchone()


def get_user_session(db, session_id):
    return db.execute("SELECT * FROM account.user_sessions WHERE id=%s", (session_id,)).fetchone()


def update_verified_contact(db, entry: VerifiedContact, field):
    if field not in {"email", "phone"}:
        raise ValueError("Unsupported identifier field")
    return db.execute(
        f"UPDATE account.users SET {field}=%s,{field}_verified_at=%s WHERE id=%s RETURNING *",
        (entry.value, entry.verified_at, entry.user_id),
    ).fetchone()


def revoke_other_sessions(db, entry: UserSession):
    db.execute(
        "UPDATE account.user_sessions SET revoked_at=COALESCE(revoked_at,%s) WHERE user_id=%s AND id<>%s",
        (entry.revoked_at, entry.user_id, entry.id),
    )


def rotate_user_session(db, entry: UserSession):
    return db.execute(
        "UPDATE account.user_sessions SET refresh_token_hash=%s WHERE id=%s RETURNING *",
        (entry.refresh_token_hash, entry.id),
    ).fetchone()


def find_account_by_identifier(db, identifier, field):
    if field not in {"email", "phone"}:
        raise ValueError("Unsupported identifier field")
    return db.execute(f"SELECT * FROM account.users WHERE {field}=%s", (identifier,)).fetchone()


def lock_account_id(db, user_id):
    db.execute("SELECT id FROM account.users WHERE id=%s FOR UPDATE", (user_id,))


def get_account(db, user_id):
    return db.execute("SELECT * FROM account.users WHERE id=%s", (user_id,)).fetchone()


def email_verification(db, user_id):
    return db.execute(
        "SELECT email,email_verified_at FROM account.users WHERE id=%s", (user_id,)
    ).fetchone()


def overwrite_other_revocations(db, entry: UserSession):
    db.execute(
        "UPDATE account.user_sessions SET revoked_at=%s WHERE user_id=%s AND id<>%s",
        (entry.revoked_at, entry.user_id, entry.id),
    )


def lock_child_ownership(db):
    db.execute("LOCK TABLE child.children IN SHARE ROW EXCLUSIVE MODE NOWAIT")


def find_owned_child(db, user_id):
    return db.execute(
        "SELECT id FROM child.children WHERE owner_user_id=%s AND deleted_at IS NULL LIMIT 1",
        (user_id,),
    ).fetchone()


def anonymize_account(db, entry: AccountUser):
    db.execute("SELECT account.anonymize_user(%s)", (entry.id,))


def finish_account_deletion(db, entry: AccountUser):
    db.execute(
        "UPDATE account.users SET auth_known_devices='[]'::jsonb,deleted_at=%s WHERE id=%s",
        (entry.deleted_at, entry.id),
    )


def set_email_verification(db, entry: AccountUser):
    db.execute(
        "UPDATE account.users SET email_verified_at=%s WHERE id=%s", (entry.email_verified_at, entry.id)
    )


def revoke_older_sessions(db, entry: UserSession):
    db.execute(
        "UPDATE account.user_sessions SET revoked_at=COALESCE(revoked_at,%s) WHERE user_id=%s AND created_at<=%s",
        (entry.revoked_at, entry.user_id, entry.created_at),
    )


def disable_revoked_devices(db, entry: DeviceTokensForUser):
    db.execute(
        "UPDATE account.device_tokens SET is_active=false WHERE user_id=%s AND session_id IN (SELECT id FROM account.user_sessions WHERE user_id=%s AND revoked_at IS NOT NULL)",
        (entry.user_id, entry.user_id),
    )


def find_session_in_history(db, token_hash):
    return db.execute(
        """
        SELECT s.user_id,s.id FROM account.auth_refresh_history h
                  JOIN account.user_sessions s ON s.id=h.session_id WHERE h.token_hash=%s
        """,
        (token_hash,),
    ).fetchone()


def find_refresh_reference(db, token_hash):
    return db.execute(
        """
        SELECT id,user_id FROM account.user_sessions WHERE refresh_token_hash=%s
               UNION ALL SELECT s.id,s.user_id FROM account.auth_refresh_history h
               JOIN account.user_sessions s ON s.id=h.session_id WHERE h.token_hash=%s LIMIT 1
        """,
        (token_hash, token_hash),
    ).fetchone()


def get_refresh_use(db, token_hash):
    return db.execute(
        "SELECT used_at FROM account.auth_refresh_history WHERE token_hash=%s", (token_hash,)
    ).fetchone()


def insert_refresh_history(db, entry: AuthRefreshHistory):
    db.execute(
        "INSERT INTO account.auth_refresh_history(token_hash,session_id,expires_at,used_at) VALUES (%s,%s,%s,%s)",
        (entry.token_hash, entry.session_id, entry.expires_at, entry.used_at),
    )


def update_account_profile(db, entry: AccountUser):
    return db.execute(
        """
        UPDATE account.users
                      SET display_name=%s, default_relationship=%s
                    WHERE id=%s
                RETURNING *
        """,
        (entry.display_name, entry.default_relationship, entry.id),
    ).fetchone()


def replace_legacy_password(db, entry: AccountUser):
    db.execute("UPDATE account.users SET password_hash=%s WHERE id=%s", (entry.password_hash, entry.id))


def lock_registration_issuance(db):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended('registration-issuance',0))")


def lock_by_contact(db, email, phone):
    return db.execute(
        "SELECT * FROM account.users WHERE email=%s OR phone=%s FOR UPDATE", (email, phone)
    ).fetchone()


def insert_pending_user(db, entry: AccountUser):
    return db.execute(
        """
        INSERT INTO account.users
                        (email,phone,password_hash,display_name,default_relationship,consented_at)
                        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *
        """,
        (
            entry.email,
            entry.phone,
            entry.password_hash,
            entry.display_name,
            entry.default_relationship,
            entry.consented_at,
        ),
    ).fetchone()


def delete_pending_user(db, entry: AccountUser):
    db.execute("DELETE FROM account.users WHERE id=%s", (entry.id,))


def activate_verified_contact(db, entry: VerifiedContact, column):
    if column not in {"email_verified_at", "phone_verified_at"}:
        raise ValueError("Unsupported verification column")
    return db.execute(
        f"UPDATE account.users SET status='active',{column}=%s WHERE id=%s RETURNING *",
        (entry.verified_at, entry.user_id),
    ).fetchone()


def set_password_change_date(db, entry: AccountUser):
    db.execute(
        "UPDATE account.users SET password_changed_at=%s WHERE id=%s",
        (entry.password_changed_at, entry.id),
    )


def clear_known_devices(db, entry: AccountUser):
    db.execute("UPDATE account.users SET auth_known_devices='[]'::jsonb WHERE id=%s", (entry.id,))


def backdate_verified_email(db, entry: AccountUser):
    db.execute(
        "UPDATE account.users SET email_verified_at=%s WHERE id=%s AND email_verified_at IS NOT NULL",
        (entry.email_verified_at, entry.id),
    )


def touch_active_user(db, entry: AccountUser, cutoff):
    db.execute(
        """UPDATE account.users SET last_login_at=%s
           WHERE id=%s AND (last_login_at IS NULL OR last_login_at<%s)""",
        (entry.last_login_at, entry.id, cutoff),
    )


def owned_child_count(db, user_id):
    return db.execute(
        "SELECT count(*) AS n FROM child.children WHERE owner_user_id=%s AND deleted_at IS NULL",
        (user_id,),
    ).fetchone()["n"]


def insert_sample_user(executor, entry: AccountUser):
    executor.execute(
        """INSERT INTO account.users
           (id,email,password_hash,display_name,default_relationship,status,consented_at,email_verified_at)
           VALUES (%s,%s,%s,%s,%s,%s,now(),now()) ON CONFLICT (id) DO NOTHING""",
        (
            str(entry.id),
            entry.email,
            entry.password_hash,
            entry.display_name,
            entry.default_relationship,
            entry.status,
        ),
    )


def install_local_auth_samples(db, template: AccountUser):
    db.execute("SELECT account.seed_local_auth_samples(%s)", (template.password_hash,))
