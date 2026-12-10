from uuid import uuid4

import psycopg
from argon2 import PasswordHasher


def test_profile_create_retry_edit_and_access(env):
    client = env["client"]
    password = "profile-test-password-42"
    password_hash = PasswordHasher().hash(password)
    with psycopg.connect(env["url"]) as db:
        db.execute("UPDATE account.users SET password_hash=%s", (password_hash,))
    tokens = {}
    for role in ("owner", "other", "edit"):
        response = client.post("/api/v1/auth/login", json={
            "email": f"{role}@example.com",
            "password": password,
            "device": {"platform": "android", "deviceId": f"child-profile-{role}"},
        })
        assert response.status_code == 200
        tokens[role] = response.json()["accessToken"]

    def auth(role):
        return {"Authorization": "Bearer " + tokens[role]}

    child_id = str(uuid4())
    body = {
        "fullName": "  Bé An  ",
        "dateOfBirth": "2026-04-02",
        "gender": "female",
        "gestationalWeeks": 35,
        "birthWeightKg": 2.45,
    }
    create = {**body, "id": child_id}
    url = "/api/v1/children"
    profile_url = f"{url}/{child_id}"
    assert client.post(url, json=create).status_code == 401
    assert client.post(url, headers=auth("owner"), json={
        **create, "dateOfBirth": "2999-01-01",
    }).status_code == 422
    assert client.post(url, headers=auth("owner"), json={
        **create, "gestationalWeeks": 21,
    }).status_code == 422
    response = client.post(url, headers=auth("owner"), json=create)
    assert response.status_code == 201, response.text
    assert response.json()["id"] == child_id
    assert response.json()["fullName"] == "Bé An"
    assert response.json()["access"]["diary"] == "edit"
    assert client.post(url, headers=auth("other"), json=create).status_code == 409
    assert client.put(f"{url}/{env['child']}", headers=auth("edit"), json=body).status_code == 403

    growth_url = f"{profile_url}/growth"
    assert client.put(growth_url + "/days/2026-10-15", headers=auth("owner"),
                      json={"weightKg": 7.0}).status_code == 200
    update = {**body, "fullName": "Bé An đã sửa", "gestationalWeeks": 36,
              "birthWeightKg": 2.60}
    assert client.put(profile_url, headers=auth("owner"), json=update).status_code == 200
    replay = client.post(url, headers=auth("owner"), json=create)
    assert replay.status_code == 200
    assert replay.json()["fullName"] == "Bé An đã sửa"

    listed = client.get(url, headers=auth("owner")).json()["children"]
    [profile] = [item for item in listed if item["id"] == child_id]
    assert profile["gestationalWeeks"] == 36
    assert float(profile["birthWeightKg"]) == 2.6
    overview = client.get(growth_url + "/tracking", headers=auth("owner")).json()
    assert len(overview["measurements"]) == 1
    with psycopg.connect(env["url"]) as db:
        assert db.execute(
            "SELECT full_name, owner_user_id FROM child.children WHERE id=%s",
            (child_id,),
        ).fetchone() == ("Bé An đã sửa", env["users"]["owner"])
    assert client.delete(profile_url, headers=auth("owner")).status_code == 200
    assert client.post(url, headers=auth("owner"), json=create).status_code == 409
