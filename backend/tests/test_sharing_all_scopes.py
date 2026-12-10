"""INT01: Integration tests for none/view/edit permissions across all 6 sharing scopes."""

import os
from uuid import uuid4

import psycopg2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor

from app.core import database as database_mod
from app.core.config import settings
from app.core.database import get_db
from app.features.activities.router import router as activities_router
from app.features.assessment.router import router as assessment_router
from app.features.auth.dependencies import current_user_id
from app.features.diary.router import router as diary_router
from app.features.growth.router import router as growth_router
from app.features.sharing.router import router as sharing_router
from app.features.teething.router import router as teething_router
from app.features.vaccination.router import router as vaccination_router
from tests.test_sharing_integration import database


@pytest.fixture
def sharing_app(database, monkeypatch):
    monkeypatch.setattr(settings, "database_url", database)
    monkeypatch.setattr(database_mod, "_pool", None)
    conn = psycopg2.connect(database, cursor_factory=RealDictCursor)
    owner, member, outsider = uuid4(), uuid4(), uuid4()
    child = uuid4()
    activity_id = uuid4()
    with conn, conn.cursor() as cur:
        cur.execute("TRUNCATE account.users, activity.activities RESTART IDENTITY CASCADE")
        for uid, email in [
            (owner, "owner@example.com"),
            (member, "member@example.com"),
            (outsider, "outsider@example.com"),
        ]:
            cur.execute(
                "INSERT INTO account.users(id,email,password_hash,display_name,status) "
                "VALUES (%s,%s,'test','Test User','active')",
                (str(uid), email),
            )
        cur.execute(
            "INSERT INTO child.children(id,owner_user_id,full_name,date_of_birth,gender) "
            "VALUES (%s,%s,'Bé An','2025-10-15','male')",
            (str(child), str(owner)),
        )
        cur.execute(
            "INSERT INTO activity.activities(id,title,content,activity_type,age_from_months,age_to_months,duration_minutes,status) "
            "VALUES (%s,'Hoạt động test','Nội dung hướng dẫn','play',0,36,10,'published')",
            (str(activity_id),),
        )
        member_row = uuid4()
        cur.execute(
            "INSERT INTO child.child_members(id,child_id,user_id,status) VALUES (%s,%s,%s,'active')",
            (str(member_row), str(child), str(member)),
        )

    app = FastAPI()
    for r in (
        sharing_router,
        growth_router,
        assessment_router,
        vaccination_router,
        teething_router,
        diary_router,
        activities_router,
    ):
        app.include_router(r)

    actor = {"id": owner}

    def db_dep():
        c = psycopg2.connect(database, cursor_factory=RealDictCursor)
        try:
            yield c
        finally:
            c.close()

    app.dependency_overrides[get_db] = db_dep
    app.dependency_overrides[current_user_id] = lambda: actor["id"]

    yield TestClient(app), conn, actor, {
        "owner": owner,
        "member": member,
        "outsider": outsider,
        "member_row": member_row,
        "child": child,
        "activity": activity_id,
    }
    conn.close()


def _set_scope(conn, member_row, scope, level):
    with conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM child.child_member_permissions WHERE member_id=%s AND data_scope=%s",
            (str(member_row), scope),
        )
        cur.execute(
            "INSERT INTO child.child_member_permissions(member_id,data_scope,access_level) VALUES (%s,%s,%s)",
            (str(member_row), scope, level),
        )


@pytest.mark.parametrize(
    "scope",
    ["growth", "assessment", "vaccination", "teething", "diary", "activities"],
)
def test_none_view_edit_enforced_across_all_six_scopes(sharing_app, scope):
    client, conn, actor, ids = sharing_app
    cid = ids["child"]
    eid = uuid4()
    aid = ids["activity"]

    endpoints = {
        "growth": (
            f"/api/v1/children/{cid}/growth/tracking",
            ("PUT", f"/api/v1/children/{cid}/growth/days/2026-10-15", {"weightKg": 9.2}),
        ),
        "assessment": (
            f"/api/v1/children/{cid}/assessment/overview",
            ("POST", f"/api/v1/children/{cid}/assessment/assessments", {"id": str(uuid4())}),
        ),
        "vaccination": (
            f"/children/{cid}/vaccinations",
            ("PUT", f"/children/{cid}/vaccine-plans", {"plans": {"bcg": True}}),
        ),
        "teething": (
            f"/api/v1/children/{cid}/teeth",
            ("PUT", f"/api/v1/children/{cid}/teeth/71", {"eruptedOn": "2026-08-12", "timezoneOffsetMinutes": 420, "expectedVersion": None}),
        ),
        "diary": (
            f"/children/{cid}/diary/entries",
            ("PUT", f"/children/{cid}/diary/entries/{eid}", {"date": "2026-10-15T10:00:00", "note": "Ghi chú"}),
        ),
        "activities": (
            f"/children/{cid}/activity-progress",
            ("PUT", f"/children/{cid}/activity-progress/{aid}", {"done": True}),
        ),
    }

    get_url, (write_method, write_url, payload) = endpoints[scope]

    # 1. Outsider is always denied (403 or 404)
    actor["id"] = ids["outsider"]
    assert client.get(get_url).status_code in (403, 404)
    assert client.request(write_method, write_url, json=payload).status_code in (403, 404)

    # 2. Member with 'none' cannot read or write
    actor["id"] = ids["member"]
    _set_scope(conn, ids["member_row"], scope, "none")
    assert client.get(get_url).status_code in (403, 404)
    assert client.request(write_method, write_url, json=payload).status_code in (403, 404)

    # 3. Member with 'view' can read (200) but cannot write (403)
    _set_scope(conn, ids["member_row"], scope, "view")
    assert client.get(get_url).status_code == 200
    assert client.request(write_method, write_url, json=payload).status_code == 403

    # 4. Member with 'edit' can read and write (not 403/404)
    _set_scope(conn, ids["member_row"], scope, "edit")
    assert client.get(get_url).status_code == 200
    write_resp = client.request(write_method, write_url, json=payload)
    assert write_resp.status_code not in (403, 404), write_resp.text
