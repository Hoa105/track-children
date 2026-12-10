import psycopg
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.features.notifications import repository
from app.features.notifications.router import get_notification_repository
from app.main import app


def test_notification_settings_commit_and_growth_failure_rolls_back(env, monkeypatch):
    password = "notification-integration-42"
    password_hash = PasswordHasher().hash(password)
    with psycopg.connect(env["url"]) as db:
        db.execute("UPDATE account.users SET password_hash=%s", (password_hash,))

    client = TestClient(app, raise_server_exceptions=False)

    def auth(role):
        login = client.post("/api/v1/auth/login", json={
            "email": f"{role}@example.com",
            "password": password,
            "device": {"platform": "android", "deviceId": f"notification-test-{role}"},
        })
        assert login.status_code == 200
        return {"Authorization": "Bearer " + login.json()["accessToken"]}

    owner, viewer = auth("owner"), auth("view")
    base = "/api/v1/notifications"
    preferences = {
        "push_enabled": True,
        "timezone_offset": 420,
        "send_hour": 9,
        "send_minute": 35,
        "growth_interval_days": 30,
    }
    assert client.put(f"{base}/preferences", headers=owner, json=preferences).status_code == 200
    loaded = client.get(f"{base}/preferences", headers=owner).json()
    assert {key: loaded[key] for key in preferences} == preferences

    path = f"{base}/growth/{env['child']}"
    baseline = {
        "weight": {"enabled": True, "mode": "custom", "interval_days": 60},
        "height": {"enabled": True, "mode": "age_based", "interval_days": None},
        "head_circumference": {"enabled": False, "mode": "custom", "interval_days": None},
    }
    assert client.put(path, headers=viewer, json=baseline).status_code == 403
    assert client.put(path, headers=owner, json=baseline).status_code == 200
    assert client.put(
        f"{path}/weight", headers=owner, json={"snoozed_until": "2026-10-20"},
    ).status_code == 200
    before = client.get(path, headers=owner).json()["metrics"]
    for metric, fields in baseline.items():
        assert {key: before[metric][key] for key in fields} == fields
    assert before["weight"]["snoozed_until"] == "2026-10-20"

    updates = {
        metric: {"enabled": True, "mode": "custom", "interval_days": 90}
        for metric in baseline
    }
    assert client.put(path, headers=owner, json={"weight": updates["weight"]}).status_code == 422
    assert client.put(path, headers=owner, json={
        **updates, "height": {**updates["height"], "interval_days": 20},
    }).status_code == 422
    writes = []
    upsert = repository.upsert_growth_setting

    def fail_second(cur, entry, *, changed):
        writes.append(entry.metric)
        if entry.metric == "height":
            cur.execute("SELECT 1/0")
        upsert(cur, entry, changed=changed)

    with monkeypatch.context() as injected:
        injected.setattr(repository, "upsert_growth_setting", fail_second)
        assert client.put(path, headers=owner, json=updates).status_code == 500
    assert writes == ["weight", "height"]
    assert client.get(path, headers=owner).json()["metrics"] == before
    assert client.put(path, headers=owner, json=updates).status_code == 200
    assert client.put(path, headers=owner, json=updates).status_code == 200
    after = client.get(path, headers=owner).json()["metrics"]
    assert all(metric["interval_days"] == 90 for metric in after.values())
    assert after["weight"]["snoozed_until"] == "2026-10-20"
