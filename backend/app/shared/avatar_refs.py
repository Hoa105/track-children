from uuid import UUID


def managed_key(value: str | None, kind: str, profile_id: UUID | str) -> str | None:
    prefix = f"avatars/{kind}/{profile_id}/"
    if not isinstance(value, str) or not value.startswith(prefix):
        return None
    name = value[len(prefix):]
    if len(name) != 36 or not name.endswith(".jpg"):
        return None
    try:
        version = UUID(hex=name[:-4])
    except ValueError:
        return None
    return value if name == f"{version.hex}.jpg" else None


def avatar_url(value: str | None, kind: str, profile_id: UUID | str) -> str | None:
    key = managed_key(value, kind, profile_id)
    if key is None:
        return None
    path = "/auth/me/avatar" if kind == "account" else f"/children/{profile_id}/avatar"
    return f"{path}?v={key.rsplit('/', 1)[1][:-4]}"
