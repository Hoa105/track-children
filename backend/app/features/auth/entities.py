"""Rows persisted by authentication and account management."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import ClassVar
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AccountUser:
    table: ClassVar[str] = "account.users"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID | None = None
    email: str | None = None
    phone: str | None = None
    password_hash: str | None = field(default=None, repr=False)
    display_name: str | None = None
    avatar_url: str | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    default_relationship: str | None = None
    status: str | None = None
    email_verified_at: datetime | None = None
    phone_verified_at: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None
    failed_login_attempts: int = 0
    locked_until: datetime | None = None
    password_changed_at: datetime | None = None
    consented_at: datetime | None = None
    auth_known_devices: list[dict] = field(default_factory=list, repr=False)


@dataclass(frozen=True, slots=True)
class VerifiedContact:
    table: ClassVar[str] = AccountUser.table

    user_id: UUID
    verified_at: datetime
    value: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class UserSession:
    table: ClassVar[str] = "account.user_sessions"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID | None = None
    user_id: UUID | None = None
    refresh_token_hash: str | None = field(default=None, repr=False)
    platform: str | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime | None = None
    remember_me: bool = True


@dataclass(frozen=True, slots=True)
class AuthTransaction:
    table: ClassVar[str] = "account.auth_transactions"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID | None = None
    purpose: str | None = None
    user_id: UUID | None = None
    session_id: UUID | None = None
    target: str | None = field(default=None, repr=False)
    channel: str | None = None
    secret_hash: str | None = field(default=None, repr=False)
    code_hash: str | None = field(default=None, repr=False)
    attempt_count: int = 0
    expires_at: datetime | None = None
    resend_at: datetime | None = None
    verified_at: datetime | None = None
    consumed_at: datetime | None = None
    invalidated_at: datetime | None = None
    metadata: dict = field(default_factory=dict, repr=False)
    created_at: datetime | None = None
    admin_user_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class LegacyAuthCode:
    """Row used by installations before migration 025."""

    table: ClassVar[str] = "account.auth_codes"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID | None = None
    user_id: UUID | None = None
    admin_user_id: UUID | None = None
    purpose: str | None = None
    channel: str | None = None
    target: str | None = field(default=None, repr=False)
    code_hash: str | None = field(default=None, repr=False)
    attempt_count: int = 0
    expires_at: datetime | None = None
    verified_at: datetime | None = None
    consumed_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuthConsentReceipt:
    table: ClassVar[str] = "account.auth_consent_receipts"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    user_id: UUID
    transaction_id: UUID | None
    documents: list[dict]
    id: UUID | None = None
    purpose: str = "account_registration"
    accepted_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuthRefreshHistory:
    table: ClassVar[str] = "account.auth_refresh_history"
    primary_key: ClassVar[tuple[str, ...]] = ("token_hash",)

    token_hash: str = field(repr=False)
    session_id: UUID
    expires_at: datetime
    used_at: datetime


@dataclass(frozen=True, slots=True)
class ExpiredRefreshHistory:
    table: ClassVar[str] = AuthRefreshHistory.table

    expires_at: datetime


@dataclass(frozen=True, slots=True)
class LimiterTransactions:
    table: ClassVar[str] = AuthTransaction.table

    limiter: bool = True


@dataclass(frozen=True, slots=True)
class SocialIdentity:
    table: ClassVar[str] = "account.social_identities"
    primary_key: ClassVar[tuple[str, ...]] = ("provider", "subject")

    provider: str | None = None
    subject: str | None = field(default=None, repr=False)
    user_id: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SocialChallengeUse:
    table: ClassVar[str] = "account.social_challenge_uses"
    primary_key: ClassVar[tuple[str, ...]] = ("token_hash",)

    token_hash: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ExpiredSocialChallenges:
    table: ClassVar[str] = SocialChallengeUse.table

    expires_at: datetime


@dataclass(frozen=True, slots=True)
class KnownDeviceRetention:
    table: ClassVar[str] = AccountUser.table

    cutoff: datetime


@dataclass(frozen=True, slots=True)
class DeletedAccountConsentRetention:
    table: ClassVar[str] = AuthConsentReceipt.table

    as_of: datetime


@dataclass(frozen=True, slots=True)
class DataDeletionRequest:
    table: ClassVar[str] = "account.data_deletion_requests"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    user_id: UUID | None = None
    reason: str | None = None
    status: str = "pending"
    scheduled_at: datetime | None = None
    requested_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancelled_by_admin: UUID | None = None
    cancel_note: str | None = None


@dataclass(frozen=True, slots=True)
class AdminUser:
    table: ClassVar[str] = "admin.admin_users"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID
    email: str | None = None
    password_hash: str | None = field(default=None, repr=False)
    full_name: str | None = None
    is_active: bool = True
    last_login_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AdminSession:
    table: ClassVar[str] = "admin.admin_sessions"
    primary_key: ClassVar[tuple[str, ...]] = ("id",)

    id: UUID | None = None
    admin_user_id: UUID | None = None
    refresh_token_hash: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime | None = None
