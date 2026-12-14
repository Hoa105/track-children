import secrets

import pytest

from scripts.validate_live_secrets import REQUIRED, issues


@pytest.fixture
def live():
    return {
        **{name: secrets.token_hex(32) for name in REQUIRED},
        "TRACK_MINIO_USER": "storage-operator",
        "AUTH_V2_ENABLED": "true",
        "AUTH_OTP_SECRET": secrets.token_hex(32),
        "CLOUD_LLM_ENABLED": "false",
    }


@pytest.mark.parametrize("name", [*REQUIRED, "AUTH_OTP_SECRET", "TRACK_MINIO_USER"])
def test_live_requires_credentials(live, name):
    del live[name]
    assert any(name in error for error in issues(live))


@pytest.mark.parametrize("value", ["track_children_dev", "change-me", "AI_SERVICE_TOKEN", "a" * 64])
def test_live_rejects_known_or_weak_token_without_disclosing_it(live, value):
    live["AI_SERVICE_TOKEN"] = value
    errors = issues(live)
    assert len(errors) == 1
    assert errors[0].startswith("AI_SERVICE_TOKEN ")
    assert value not in errors[0].removeprefix("AI_SERVICE_TOKEN ")


def test_live_rejects_credentials_shared_between_services(live):
    live["TRACK_AI_DB_PASSWORD"] = live["TRACK_DB_PASSWORD"]
    assert issues(live) == ["TRACK_AI_DB_PASSWORD must differ from TRACK_DB_PASSWORD"]


def test_cloud_key_only_required_when_cloud_enabled(live):
    assert issues(live) == []
    live.update(CLOUD_LLM_ENABLED="true", LLM_PROVIDER="gemini")
    assert issues(live) == ["GEMINI_API_KEY is required"]
    live["GEMINI_API_KEY"] = secrets.token_hex(32)
    assert issues(live) == []
