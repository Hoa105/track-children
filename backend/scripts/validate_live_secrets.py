"""Validate the effective Live environment without printing credentials."""

import os
import re
import sys
from collections.abc import Mapping

REQUIRED = {
    "TRACK_DB_PASSWORD": 24,
    "TRACK_AI_DB_PASSWORD": 24,
    "TRACK_MINIO_PASSWORD": 24,
    "AUTH_SECRET": 32,
    "AI_SERVICE_TOKEN": 32,
}
PLACEHOLDER = re.compile(
    r"^(?:minioadmin|postgres|track_children(?:_dev)?|admin|test|demo|password)$"
    r"|change[-_ ]?me|replace[-_ ]?(?:me|this|with)|placeholder|^your[-_ ]|^example",
    re.I,
)
IDENTIFIER = re.compile(r"[A-Z][A-Z0-9_]*")


def issues(env: Mapping[str, str]) -> list[str]:
    invalid = []
    required = REQUIRED.copy()
    if env.get("AUTH_V2_ENABLED", "false").lower() in ("true", "1", "yes", "on"):
        required["AUTH_OTP_SECRET"] = 32
    cloud_enabled = env.get("CLOUD_LLM_ENABLED", "false").lower()
    if cloud_enabled in ("true", "1", "yes", "on"):
        provider = env.get("LLM_PROVIDER", "gemini")
        key = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY"}.get(provider)
        if key:
            required[key] = 24
        else:
            invalid.append("LLM_PROVIDER must identify a supported provider")
    elif cloud_enabled not in ("false", "0", "no", "off"):
        invalid.append("CLOUD_LLM_ENABLED must be a boolean")
    for flag in ("DEV_AUTH", "AUTH_SKIP_OTP", "AUTH_OTP_PREVIEW"):
        if env.get(flag, "false").lower() not in ("false", "0", "no", "off"):
            invalid.append(f"{flag} must be disabled in Live")

    used: dict[str, str] = {}
    for name, minimum in required.items():
        value = env.get(name, "")
        if not value.strip():
            invalid.append(f"{name} is required")
        elif IDENTIFIER.fullmatch(value) or PLACEHOLDER.search(value):
            invalid.append(f"{name} uses a variable name, default or placeholder")
        elif len(value) < minimum or len(set(value)) < 10 or not re.fullmatch(r"[!-~]+", value):
            invalid.append(f"{name} must contain at least {minimum} characters with sufficient variety")
        elif name in ("TRACK_DB_PASSWORD", "TRACK_AI_DB_PASSWORD") and not re.fullmatch(r"[A-Za-z0-9._~-]+", value):
            invalid.append(f"{name} must use URI-safe characters")
        elif value in used:
            invalid.append(f"{name} must differ from {used[value]}")
        else:
            used[value] = name

    user = env.get("TRACK_MINIO_USER", "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", user) or PLACEHOLDER.search(user) or IDENTIFIER.fullmatch(user):
        invalid.append("TRACK_MINIO_USER must be a non-default storage username")
    if user and user == env.get("TRACK_MINIO_PASSWORD"):
        invalid.append("TRACK_MINIO_PASSWORD must differ from TRACK_MINIO_USER")
    return invalid


if __name__ == "__main__":
    errors = issues(os.environ)
    for error in errors:
        print(error, file=sys.stderr)
    sys.exit(bool(errors))
