import psycopg
from argon2 import PasswordHasher


def test_old_devices_cannot_restore_removed_marks(env):
    client = env["client"]
    password = "activity-integration-42"
    with psycopg.connect(env["url"]) as db:
        db.execute("UPDATE account.users SET password_hash=%s", (PasswordHasher().hash(password),))
        db.execute(
            """INSERT INTO child.child_member_permissions(member_id, data_scope, access_level)
               SELECT id, 'activities', 'view' FROM child.child_members WHERE child_id=%s AND user_id=%s""",
            (env["child"], env["users"]["view"]),
        )

    def auth(role, device):
        session = client.post("/api/v1/auth/login", json={
            "email": f"{role}@example.com",
            "password": password,
            "device": {"platform": "android", "deviceId": device},
        })
        assert session.status_code == 200
        return {"Authorization": "Bearer " + session.json()["accessToken"]}

    first = auth("owner", "activity-first-phone")
    second = auth("owner", "activity-second-phone")
    viewer = auth("view", "activity-viewer")
    activity_id = "b5efa029-54b0-50ed-aa36-1a2b9efc06d9"
    assert any(row["id"] == activity_id for row in client.get("/activities").json())
    progress_list = f"/children/{env['child']}/activity-progress"
    progress = f"{progress_list}/{activity_id}"
    favorites_list = "/me/activity-favorites"
    favorite = f"{favorites_list}/{activity_id}"
    legacy = {"legacyImport": "true"}

    assert client.put(progress, params=legacy, json={"done": True}, headers=viewer).status_code == 403
    assert client.put(progress, params=legacy, json={"done": True}, headers=first).status_code == 200
    assert client.put(favorite, params=legacy, headers=first).json() == [activity_id]
    assert client.get(progress_list, headers=second).json()[0]["activityId"] == activity_id
    assert client.get(favorites_list, headers=second).json() == [activity_id]
    assert client.get(favorites_list, headers=viewer).json() == []

    assert client.put(progress, json={"done": False}, headers=second).json() == []
    assert client.delete(favorite, headers=second).json() == []
    assert client.put(progress, params=legacy, json={"done": True}, headers=first).json() == []
    assert client.put(favorite, params=legacy, headers=first).json() == []
    assert client.get(progress_list, headers=viewer).json() == []

    # A deliberate new mark is still allowed.
    assert client.put(progress, json={"done": True}, headers=first).json()[0]["status"] == "done"
    assert client.put(favorite, headers=first).json() == [activity_id]
