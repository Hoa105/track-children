from contextlib import contextmanager
from io import BytesIO

import psycopg
import pytest
from argon2 import PasswordHasher
from PIL import Image

from app.features import avatars
from app.shared import storage


def photo(color):
    file = BytesIO()
    Image.new("RGB", (640, 320), color).save(file, "PNG")
    return {"file": ("image.png", file.getvalue(), "image/png")}


def test_private_avatars_replace_delete_and_preserve_previous_on_failure(env, monkeypatch):
    client = env["client"]
    password = "avatar-integration-42"
    with psycopg.connect(env["url"]) as db:
        db.execute("UPDATE account.users SET password_hash=%s", (PasswordHasher().hash(password),))

    def auth(role, device):
        login = client.post("/api/v1/auth/login", json={
            "email": f"{role}@example.com",
            "password": password,
            "device": {"platform": "android", "deviceId": device},
        })
        assert login.status_code == 200
        return {"Authorization": "Bearer " + login.json()["accessToken"]}

    owner = auth("owner", "avatar-owner-1")
    second_device = auth("owner", "avatar-owner-2")
    viewer = auth("view", "avatar-viewer")
    stranger = auth("other", "avatar-stranger")
    account_path = "/api/v1/auth/me/avatar"
    child_path = f"/api/v1/children/{env['child']}/avatar"
    assert client.get(account_path).status_code == 401
    assert client.get(child_path, headers=stranger).status_code == 404
    assert client.delete(child_path, headers=stranger).status_code == 404
    assert client.put(child_path, headers=viewer, files=photo("red")).status_code == 403
    assert client.delete(child_path, headers=viewer).status_code == 403

    keys = []

    def avatar_key(table, profile_id):
        with psycopg.connect(env["url"]) as db:
            key = db.execute(
                f"SELECT avatar_url FROM {table} WHERE id=%s", (profile_id,),
            ).fetchone()[0]
        if key:
            keys.append(key)
        return key

    def fail_upload(*args):
        raise storage.StorageError("test MinIO write unavailable")

    try:
        saved = client.put(account_path, headers=owner, files=photo("red"))
        assert saved.status_code == 200, saved.text
        first = avatar_key("account.users", env["users"]["owner"])
        profile = client.get("/api/v1/auth/me", headers=second_device).json()
        assert profile["avatarUrl"] == saved.json()["avatarUrl"]
        account_photo = client.get(account_path, headers=second_device)
        assert account_photo.headers["cache-control"] == "private, no-store"
        assert Image.open(BytesIO(account_photo.content)).size == (512, 256)
        assert client.get(account_path, headers=stranger).status_code == 404

        with monkeypatch.context() as outage:
            outage.setattr(storage, "put", fail_upload)
            assert client.put(account_path, headers=owner, files=photo("blue")).status_code == 503
        assert avatar_key("account.users", env["users"]["owner"]) == first
        assert client.get(account_path, headers=owner).content == account_photo.content

        changed = client.put(account_path, headers=owner, files=photo("blue"))
        assert changed.status_code == 200
        assert changed.json()["avatarUrl"] != saved.json()["avatarUrl"]
        assert client.get("/api/v1/auth/me", headers=second_device).json()["avatarUrl"] == changed.json()["avatarUrl"]
        assert client.get(account_path, headers=second_device).content != account_photo.content
        assert avatar_key("account.users", env["users"]["owner"]) != first
        with pytest.raises(storage.StorageError):
            storage.read(first, 1_000_000)
        assert client.delete(account_path, headers=second_device).json() == {"avatarUrl": None}
        assert avatar_key("account.users", env["users"]["owner"]) is None
        assert client.get("/api/v1/auth/me", headers=owner).json()["avatarUrl"] is None
        assert client.get(account_path, headers=owner).status_code == 404

        invalid = {"file": ("fake.png", b"\x89PNG\r\n\x1a\ninvalid", "image/png")}
        assert client.put(child_path, headers=owner, files=invalid).status_code == 415
        child = client.put(child_path, headers=owner, files=photo("green"))
        assert child.status_code == 200, child.text
        child_key = avatar_key("child.children", env["child"])
        listed = client.get("/api/v1/children", headers=viewer).json()["children"]
        assert listed[0]["avatarUrl"] == child.json()["avatarUrl"]
        assert client.get(child_path, headers=viewer).content == storage.read(child_key, 1_000_000)

        attempted_keys = []
        real_put = storage.put
        real_transaction = avatars.transaction
        transaction_count = 0

        def record_upload(key, *args):
            attempted_keys.append(key)
            real_put(key, *args)

        @contextmanager
        def rollback_avatar_update():
            nonlocal transaction_count
            transaction_count += 1
            with real_transaction() as db:
                yield db
                if transaction_count == 2:
                    raise psycopg.OperationalError("test failure before avatar commit")

        with monkeypatch.context() as outage:
            outage.setattr(storage, "put", record_upload)
            outage.setattr(avatars, "transaction", rollback_avatar_update)
            assert client.put(child_path, headers=owner, files=photo("yellow")).status_code == 503
        keys.extend(attempted_keys)
        failed_key, = attempted_keys
        assert avatar_key("child.children", env["child"]) == child_key
        with pytest.raises(storage.StorageError):
            storage.read(failed_key, 1_000_000)
        assert client.get(child_path, headers=viewer).status_code == 200

        transaction_count = 0

        @contextmanager
        def fail_after_avatar_commit():
            nonlocal transaction_count
            transaction_count += 1
            with real_transaction() as db:
                yield db
            if transaction_count == 2:
                raise psycopg.OperationalError("test connection loss after avatar commit")

        with monkeypatch.context() as outage:
            outage.setattr(avatars, "transaction", fail_after_avatar_commit)
            replaced = client.put(child_path, headers=owner, files=photo("blue"))
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["avatarUrl"] != child.json()["avatarUrl"]
        with pytest.raises(storage.StorageError):
            storage.read(child_key, 1_000_000)
        child_key = avatar_key("child.children", env["child"])
        assert client.get(child_path, headers=viewer).content == storage.read(child_key, 1_000_000)
        with psycopg.connect(env["url"]) as db:
            db.execute(
                "UPDATE child.child_members SET status='revoked' WHERE child_id=%s AND user_id=%s",
                (env["child"], env["users"]["view"]),
            )
        assert client.get(child_path, headers=viewer).status_code == 404
        assert client.delete(child_path, headers=owner).json() == {"avatarUrl": None}
        assert client.get(child_path, headers=owner).status_code == 404
        with pytest.raises(storage.StorageError):
            storage.read(child_key, 1_000_000)
    finally:
        for key in set(keys):
            storage.remove(key)
