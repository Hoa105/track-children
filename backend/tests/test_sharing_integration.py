"""Chia sẻ hồ sơ bé trên PostgreSQL thật. Dùng database riêng có tên kết thúc bằng _sharing_test."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock
from uuid import UUID, uuid4

import psycopg2
import psycopg
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor
from psycopg.rows import dict_row

from app.core.database import get_db
from app.features.auth.dependencies import current_user_id
from app.features.diary.router import router as diary_router
from app.features.sharing import repository
from app.features.sharing.entities import (
    ChildInvitation, ChildMember, ChildMemberPermission,
)
from app.features.sharing.errors import SharingError, SharingErrorKind
from app.features.sharing.router import router
from app.features.sharing.schemas import InvitationCreate
from app.features.sharing.service import SharingService
from app.shared.change_log_repository import log_change
from app.shared.entities import ChildDataChangeLog


@pytest.fixture(scope="module")
def database():
    url = os.environ.get("SHARING_TEST_DATABASE_URL")
    if not url:
        pytest.skip("SHARING_TEST_DATABASE_URL is required")
    params = psycopg2.extensions.parse_dsn(url)
    assert params.get("dbname", "").endswith("_sharing_test"), "Dedicated test database required"
    with psycopg2.connect(url) as conn, conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS public.schema_migrations (version text PRIMARY KEY)")
        for path in sorted((Path(__file__).parents[1] / "migrations").glob("*.sql")):
            cur.execute("SELECT 1 FROM public.schema_migrations WHERE version = %s", (path.stem,))
            if cur.fetchone() is None:
                sql = path.read_text(encoding="utf-8-sig")
                executable = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
                if any(
                    line.strip() and not line.lstrip().startswith("--")
                    for line in executable.splitlines()
                ):
                    cur.execute(sql)
                cur.execute("INSERT INTO public.schema_migrations VALUES (%s)", (path.stem,))
    return url


class Env:
    def __init__(self, url):
        self.url = url
        self.conn = psycopg2.connect(url, cursor_factory=RealDictCursor)
        self.owner, self.invitee, self.later, self.outsider = (uuid4() for _ in range(4))
        self.child = uuid4()
        self.email = {}
        with self.conn, self.conn.cursor() as cur:
            for user in (self.owner, self.invitee, self.outsider):
                self._user(cur, user)
            cur.execute(
                """INSERT INTO child.children (id,owner_user_id,full_name,date_of_birth,gender)
                   VALUES (%s,%s,'Bé Sharing','2025-01-01','female')""",
                (str(self.child), str(self.owner)),
            )
        self.user = self.owner
        app = FastAPI()
        app.include_router(router)
        app.include_router(diary_router)
        app.dependency_overrides[get_db] = lambda: self.conn
        app.dependency_overrides[current_user_id] = lambda: self.user
        self.client = TestClient(app)

    def _user(self, cur, user):
        self.email[user] = f"{user}@example.test"
        cur.execute(
            """INSERT INTO account.users (id,email,password_hash,display_name,status)
               VALUES (%s,%s,'test',%s,'active')""",
            (str(user), self.email[user], f"User {str(user)[:4]}"),
        )

    def register_later(self):
        with self.conn, self.conn.cursor() as cur:
            self._user(cur, self.later)

    def as_(self, user):
        self.user = user
        return self.client

    def invite(self, email, **permissions):
        return self.as_(self.owner).post(
            f"/api/v1/children/{self.child}/sharing/invitations",
            json={"email": email, "relationship": "maternal_grandmother", "permissions": permissions},
        )

    def close(self):
        with self.conn, self.conn.cursor() as cur:
            cur.execute("DELETE FROM child.children WHERE id=%s", (str(self.child),))
            users = [str(u) for u in (self.owner, self.invitee, self.later, self.outsider)]
            cur.execute("DELETE FROM child.child_invitations WHERE inviter_id = ANY(%s::uuid[])", (users,))
            cur.execute("DELETE FROM account.users WHERE id = ANY(%s::uuid[])", (users,))
        self.conn.close()


@pytest.fixture
def env(database):
    e = Env(database)
    yield e
    e.close()


def _incoming(env, user):
    response = env.as_(user).get("/api/v1/sharing/invitations")
    assert response.status_code == 200
    return response.json()["invitations"]


@pytest.mark.parametrize(
    "entity", [ChildInvitation, ChildMember, ChildMemberPermission, ChildDataChangeLog]
)
def test_sharing_entities_match_database_columns_and_primary_keys(env, entity):
    schema, table = entity.table.split(".")
    with env.conn.cursor() as cur:
        cur.execute(
            """SELECT column_name FROM information_schema.columns
               WHERE table_schema=%s AND table_name=%s""",
            (schema, table),
        )
        assert {row["column_name"] for row in cur.fetchall()} == {
            field.name for field in fields(entity)
        }
        cur.execute(
            """SELECT k.column_name
               FROM information_schema.table_constraints t
               JOIN information_schema.key_column_usage k
                 USING (constraint_catalog, constraint_schema, constraint_name, table_schema, table_name)
               WHERE t.table_schema=%s AND t.table_name=%s AND t.constraint_type='PRIMARY KEY'
               ORDER BY k.ordinal_position""",
            (schema, table),
        )
        assert tuple(row["column_name"] for row in cur.fetchall()) == entity.primary_key


def test_invite_accept_and_permissions_apply(env):
    created = env.invite(env.email[env.invitee], diary="view", growth="edit")
    assert created.status_code == 201
    assert created.json().keys() == {"id", "status", "expires_at", "invite_code"}
    assert created.json()["status"] == "pending"

    incoming = _incoming(env, env.invitee)
    assert len(incoming) == 1
    assert incoming[0]["child_name"] == "Bé Sharing"
    assert "child_nickname" not in incoming[0]
    assert "child_date_of_birth" not in incoming[0]
    assert incoming[0]["proposed_permissions"] == {"diary": "view", "growth": "edit"}
    assert _incoming(env, env.outsider) == []

    invitation = incoming[0]["id"]
    assert env.as_(env.outsider).post(f"/api/v1/sharing/invitations/{invitation}/accept").status_code == 404
    accepted = env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept")
    assert accepted.status_code == 200
    assert _incoming(env, env.invitee) == []

    # Quyền "view" nhật ký: đọc được, không ghi được; người ngoài không thấy hồ sơ
    entries = f"/children/{env.child}/diary/entries"
    assert env.as_(env.invitee).get(entries).status_code == 200
    write = env.as_(env.invitee).put(
        f"{entries}/e1", json={"date": "2026-01-01T10:00:00", "note": "Bé tập đi"}
    )
    assert write.status_code == 403
    assert env.as_(env.outsider).get(entries).status_code == 404

    sharing = env.as_(env.owner).get(f"/api/v1/children/{env.child}/sharing").json()
    assert [m["permissions"] for m in sharing["members"]] == [{"diary": "view", "growth": "edit"}]
    # Chỉ chủ hồ sơ xem / sửa được danh sách chia sẻ
    assert env.as_(env.invitee).get(f"/api/v1/children/{env.child}/sharing").status_code == 404


def test_invitation_for_unregistered_email_is_claimed_after_signup(env):
    email = f"{env.later}@example.test"
    assert env.invite(email, diary="edit").status_code == 201
    env.register_later()

    incoming = _incoming(env, env.later)
    assert [i["proposed_permissions"] for i in incoming] == [{"diary": "edit"}]
    response = env.as_(env.later).post(f"/api/v1/sharing/invitations/{incoming[0]['id']}/accept")
    assert response.status_code == 200


def test_invite_rules(env):
    assert env.invite(env.email[env.owner], diary="view").status_code == 400  # tự mời
    assert env.invite(env.email[env.invitee], diary="view").status_code == 201
    assert env.invite(env.email[env.invitee], diary="edit").status_code == 409  # mời trùng
    assert env.invite("a@example.test", diary="view").status_code == 201
    assert env.invite("b@example.test", diary="view").status_code == 201
    full = env.invite("c@example.test", diary="view")
    assert full.status_code == 409 and "3 vị trí" in full.json()["detail"]
    # Người ngoài không mời được thay chủ hồ sơ
    response = env.as_(env.outsider).post(
        f"/api/v1/children/{env.child}/sharing/invitations",
        json={"email": "d@example.test", "relationship": "caregiver", "permissions": {"diary": "view"}},
    )
    assert response.status_code == 404


def test_concurrent_invites_by_email_and_phone_match_one_account(env):
    phone = f"+849{env.invitee.int % 10**8:08d}"
    with env.conn, env.conn.cursor() as cur:
        cur.execute("UPDATE account.users SET phone=%s WHERE id=%s", (phone, str(env.invitee)))
    ready = Barrier(2, timeout=10)

    def invite(contact):
        body = InvitationCreate(relationship="caregiver", permissions={"diary": "view"}, **contact)
        conn = psycopg2.connect(env.url, cursor_factory=RealDictCursor)
        try:
            ready.wait()
            SharingService(conn, repository, log_change).create_invitation(
                env.child, env.owner, email=body.email, phone=body.phone,
                relationship=body.relationship, permissions=body.permissions,
            )
            return 201
        except SharingError as exc:
            assert exc.kind is SharingErrorKind.CONFLICT
            return 409
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(invite, [{"email": env.email[env.invitee]}, {"phone": phone}]))
    assert sorted(statuses) == [201, 409]
    assert len(_incoming(env, env.invitee)) == 1


def test_accepting_one_legacy_invitation_closes_the_other(env):
    email = f"{env.later}@example.test"
    phone = f"+849{env.later.int % 10**8:08d}"
    chosen = env.invite(email, diary="view").json()["id"]
    other = env.as_(env.owner).post(
        f"/api/v1/children/{env.child}/sharing/invitations",
        json={"phone": phone, "relationship": "caregiver", "permissions": {"diary": "edit"}},
    ).json()["id"]
    env.register_later()
    with env.conn, env.conn.cursor() as cur:
        cur.execute("UPDATE account.users SET phone=%s WHERE id=%s", (phone, str(env.later)))
    assert {item["id"] for item in _incoming(env, env.later)} == {chosen, other}

    assert env.as_(env.later).post(f"/api/v1/sharing/invitations/{chosen}/accept").status_code == 200
    assert env.as_(env.later).post(f"/api/v1/sharing/invitations/{other}/accept").status_code == 404
    sharing = env.as_(env.owner).get(f"/api/v1/children/{env.child}/sharing").json()
    assert sharing["members"][0]["permissions"] == {"diary": "view"}
    assert sharing["invitations"] == []
    assert sharing["remainingSlots"] == 2


def test_failed_permission_write_rolls_back_membership_and_keeps_invitation(env):
    invitation = env.invite(env.email[env.invitee], diary="view").json()["id"]

    def write_then_fail(cur, permission):
        repository.upsert_permission(cur, permission)
        raise RuntimeError("Simulated failure after permission write")

    failing_repository = Mock(spec=repository, wraps=repository)
    failing_repository.upsert_permission.side_effect = write_then_fail
    service = SharingService(env.conn, failing_repository, log_change)
    with pytest.raises(RuntimeError, match="Simulated failure"):
        service.accept_invitation(UUID(invitation), env.invitee)

    assert [row["id"] for row in _incoming(env, env.invitee)] == [invitation]
    sharing = env.as_(env.owner).get(f"/api/v1/children/{env.child}/sharing").json()
    assert sharing["members"] == []
    assert env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept").status_code == 200


def test_expired_invitation_no_longer_uses_a_slot(env):
    expired = env.invite("expired@example.test", diary="view").json()["id"]
    assert env.invite("second@example.test", diary="view").status_code == 201
    assert env.invite("third@example.test", diary="view").status_code == 201
    sharing_path = f"/api/v1/children/{env.child}/sharing"
    assert env.as_(env.owner).get(sharing_path).json()["remainingSlots"] == 0
    with env.conn, env.conn.cursor() as cur:
        cur.execute(
            "UPDATE child.child_invitations SET expires_at=now() - interval '1 day' WHERE id=%s",
            (expired,),
        )
    sharing = env.as_(env.owner).get(sharing_path).json()
    assert sharing["remainingSlots"] == 1
    assert len(sharing["invitations"]) == 2
    assert env.invite("expired@example.test", diary="view").status_code == 201


def test_owner_cancels_and_invitee_declines(env):
    first = env.invite(env.email[env.invitee], diary="view").json()["id"]
    cancel = f"/api/v1/children/{env.child}/sharing/invitations/{first}"
    assert env.as_(env.invitee).delete(cancel).status_code == 404  # không phải chủ hồ sơ
    assert env.as_(env.owner).delete(cancel).status_code == 204
    assert _incoming(env, env.invitee) == []
    assert env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{first}/accept").status_code == 404

    second = env.invite(env.email[env.invitee], diary="view").json()["id"]
    assert env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{second}/decline").status_code == 204
    assert _incoming(env, env.invitee) == []
    # Huỷ / từ chối giải phóng vị trí: mời lại được
    assert env.invite(env.email[env.invitee], diary="view").status_code == 201


def test_member_leaves_and_rejoins_with_new_permissions_only(env):
    invitation = env.invite(env.email[env.invitee], diary="edit", growth="edit").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept")

    leave = f"/api/v1/children/{env.child}/sharing/leave"
    assert env.as_(env.owner).post(leave).status_code == 409  # chủ hồ sơ không rời được
    assert env.as_(env.invitee).post(leave).status_code == 204
    entries = f"/children/{env.child}/diary/entries"
    assert env.as_(env.invitee).get(entries).status_code == 404
    assert env.as_(env.invitee).post(leave).status_code == 404

    again = env.invite(env.email[env.invitee], diary="view").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{again}/accept")
    members = env.as_(env.owner).get(f"/api/v1/children/{env.child}/sharing").json()["members"]
    assert [m["permissions"] for m in members] == [{"diary": "view"}]  # quyền growth cũ không còn


def test_revoked_member_loses_access(env):
    invitation = env.invite(env.email[env.invitee], diary="edit").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept")
    member = env.as_(env.owner).get(f"/api/v1/children/{env.child}/sharing").json()["members"][0]["id"]

    update = env.as_(env.owner).put(
        f"/api/v1/children/{env.child}/sharing/members/{member}",
        json={"permissions": {"diary": "none"}},
    )
    assert update.status_code == 200
    entries = f"/children/{env.child}/diary/entries"
    assert env.as_(env.invitee).get(entries).status_code == 404

    env.as_(env.owner).put(
        f"/api/v1/children/{env.child}/sharing/members/{member}",
        json={"permissions": {"diary": "view"}},
    )
    assert env.as_(env.invitee).get(entries).status_code == 200
    assert env.as_(env.owner).delete(f"/api/v1/children/{env.child}/sharing/members/{member}").status_code == 204
    assert env.as_(env.invitee).get(entries).status_code == 404
    assert isinstance(UUID(member), UUID)


def test_owner_deletion_and_ai_retry_survive_new_connections(env, monkeypatch):
    from app.features.children import ai_cleanup
    from app.features.children import router as children
    from app.features.diary_ai.router import router as diary_ai_router
    from app.shared.clients.ai_service import AiServiceError

    def connect():
        return psycopg.connect(env.url, row_factory=dict_row)

    monkeypatch.setattr(children, "transaction", connect)
    env.client.app.include_router(children.router)
    env.client.app.include_router(diary_ai_router)
    invitation = env.invite(env.email[env.invitee], diary="edit").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept")
    child_path = f"/api/v1/children/{env.child}"
    for actor in (env.invitee, env.outsider):
        assert env.as_(actor).delete(child_path).status_code == 403
    with connect() as db:
        assert db.execute("SELECT 1 FROM child.ai_cleanup WHERE child_id=%s", (env.child,)).fetchone() is None

    response = env.as_(env.owner).delete(child_path)
    assert response.status_code == 200 and response.json()["aiCleanupStatus"] == "pending"
    assert env.as_(env.owner).get(f"/children/{env.child}/diary/entries").status_code == 404
    assert env.as_(env.owner).get("/api/v1/children").json()["children"] == []
    upload = env.as_(env.owner).post(
        f"/children/{env.child}/diary/video-insights",
        data={"activity": "{}", "consent": "true"},
        files={"video": ("fixture.mp4", b"fixture", "video/mp4")},
    )
    assert upload.status_code == 404

    def unavailable(child_id):
        assert child_id == env.child
        with connect() as db:
            assert db.execute("SELECT deleted_at FROM child.children WHERE id=%s",
                              (child_id,)).fetchone()["deleted_at"] is not None
            assert db.execute("SELECT lease_id FROM child.ai_cleanup WHERE child_id=%s",
                              (child_id,)).fetchone()["lease_id"] is not None
        raise AiServiceError(503, "synthetic service outage")

    assert ai_cleanup.deliver_one(connect, unavailable)
    with connect() as db:
        row = db.execute("SELECT status,attempts FROM child.ai_cleanup WHERE child_id=%s", (env.child,)).fetchone()
        assert row == {"status": "failed", "attempts": 1}
        db.execute("UPDATE child.ai_cleanup SET available_at=now() WHERE child_id=%s", (env.child,))
    deliveries = []
    assert ai_cleanup.deliver_one(connect, deliveries.append)
    assert deliveries == [env.child]
    with connect() as db:
        row = db.execute("SELECT status,attempts,completed_at FROM child.ai_cleanup WHERE child_id=%s",
                         (env.child,)).fetchone()
        assert row["status"] == "done" and row["attempts"] == 2 and row["completed_at"]
        db.execute("DELETE FROM child.ai_cleanup WHERE child_id=%s", (env.child,))


def test_cloud_submission_requires_diary_and_activities_edit(env, monkeypatch):
    from app.features.diary_ai import service as diary_ai
    from app.features.diary_ai.router import router as diary_ai_router

    env.client.app.include_router(diary_ai_router)
    invitation = env.invite(env.email[env.invitee], diary="view", activities="view").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invitation}/accept")
    sharing_path = f"/api/v1/children/{env.child}/sharing"
    member = env.as_(env.owner).get(sharing_path).json()["members"][0]["id"]
    sent = []

    def capture(child_id, user_id, insight_ids, *, cloud_consent):
        sent.append((child_id, user_id, cloud_consent))
        raise HTTPException(503, "fixture")

    video_capture = Mock(side_effect=HTTPException(503, "fixture"))
    monkeypatch.setattr(diary_ai, "create_progress_review", capture)
    monkeypatch.setattr(diary_ai, "create_insight", video_capture)
    diary_path = f"/children/{env.child}/diary"
    payload = {"insightIds": [str(uuid4()), str(uuid4())], "cloudConsent": True}
    member_path = f"{sharing_path}/members/{member}"

    for diary, activities, status in (
        ("view", "edit", 403),
        ("edit", "view", 403),
        ("edit", "edit", 503),
        ("edit", "view", 403),
        ("edit", "none", 404),
    ):
        assert env.as_(env.owner).put(
            member_path, json={"permissions": {"diary": diary, "activities": activities}},
        ).status_code == 200
        client = env.as_(env.invitee)
        assert client.post(f"{diary_path}/progress-reviews", json=payload).status_code == status
        assert client.post(
            f"{diary_path}/video-insights",
            data={"consent": "true", "activity": json.dumps({
                "id": "g0-9", "title": "Jumping", "group": "gross_motor",
                "ageFromMonths": 20, "ageToMonths": 30,
            })},
            files={"video": ("clip.mp4", b"fixture", "video/mp4")},
        ).status_code == status

    assert sent == [(env.child, env.invitee, True)]
    video_capture.assert_called_once()


def test_backend_http_cleanup_clears_ai_database_and_recovers_lost_response(env, monkeypatch):
    from app.core.config import settings
    from app.features.children import ai_cleanup
    from app.features.children import router as children
    from app.shared.clients.ai_service import AiServiceError, delete_child_insights

    ai_url = os.environ.get("RV07_AI_TEST_DATABASE_URL")
    service_url = os.environ.get("RV07_AI_TEST_SERVICE_URL")
    if not ai_url or not service_url:
        pytest.skip("Dedicated AI PostgreSQL and HTTP service required for RV-07")
    assert psycopg.conninfo.conninfo_to_dict(ai_url)["dbname"].endswith("_test")
    assert service_url == "http://127.0.0.1:18001"
    monkeypatch.setattr(settings, "ai_service_url", service_url)
    monkeypatch.setattr(settings, "ai_service_token", "generated-rv07-test-token")

    def connect():
        return psycopg.connect(env.url, row_factory=dict_row)

    monkeypatch.setattr(children, "transaction", connect)
    env.client.app.include_router(children.router)
    with psycopg.connect(ai_url) as db:
        insight_ids = [row[0] for row in db.execute(
            """INSERT INTO ai_vision.diary_video_insights
               (child_id, requested_by, activity_ref, activity_group, context, consented_at, status, result)
               SELECT %s,%s,'fixture','gross_motor','{}'::jsonb,now(),'done','{"canAssess":true}'::jsonb
               FROM generate_series(1,2) RETURNING id""",
            (env.child, env.owner),
        ).fetchall()]
        db.execute(
            """INSERT INTO ai_vision.progress_reviews
               (child_id,requested_by,activity_title,insight_ids,period_from,period_to,result,metrics,prompt_version)
               VALUES (%s,%s,'fixture',%s,current_date,current_date,'{}','[]','fixture')""",
            (env.child, env.owner, insight_ids),
        )
    response = env.as_(env.owner).delete(f"/api/v1/children/{env.child}")
    assert response.status_code == 200 and response.json()["aiCleanupStatus"] == "pending"

    def lost_response(child_id):
        delete_child_insights(child_id)
        raise AiServiceError(503, "fixture lost response")

    assert ai_cleanup.deliver_one(connect, lost_response)
    with psycopg.connect(ai_url) as db:
        for table in ("diary_video_insights", "progress_reviews"):
            assert db.execute(f"SELECT count(*) FROM ai_vision.{table} WHERE child_id=%s", (env.child,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM ai_vision.deleted_children WHERE child_id=%s",
                          (env.child,)).fetchone() == (1,)
    with connect() as db:
        assert db.execute("SELECT status FROM child.ai_cleanup WHERE child_id=%s", (env.child,)).fetchone()["status"] == "failed"
        db.execute("UPDATE child.ai_cleanup SET available_at=now() WHERE child_id=%s", (env.child,))
    assert ai_cleanup.deliver_one(connect)
    with connect() as db:
        assert db.execute("SELECT status FROM child.ai_cleanup WHERE child_id=%s", (env.child,)).fetchone()["status"] == "done"
        db.execute("DELETE FROM child.ai_cleanup WHERE child_id=%s", (env.child,))
