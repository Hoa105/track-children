"""RV-07.1 integration against isolated PostgreSQL and MinIO."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
import subprocess
import sys
from threading import Event
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row
from starlette.datastructures import UploadFile

from app.core.config import settings
from app.features.children import media_cleanup
from app.features.children.service import delete_child
from app.features.diary import service as diary
from app.shared import storage
from tests.test_sharing_integration import database, env
from tests.test_storage_minio import minio


def connector(env):
    @contextmanager
    def connect():
        with psycopg.connect(env.url, row_factory=dict_row) as db:
            yield db

    return connect


@pytest.fixture(autouse=True)
def clean_fixture_queue(env):
    # The shared test database may contain cleanup jobs from earlier API tests.
    with connector(env)() as db:
        db.execute("DELETE FROM child.media_cleanup")


def put(key):
    storage.put(key, BytesIO(b"synthetic-fixture"), 17, "application/octet-stream")


def inspect_task(connect, child):
    with connect() as db:
        return db.execute("SELECT * FROM child.media_cleanup WHERE child_id=%s", (child,)).fetchone()


def make_due(connect, child):
    with connect() as db:
        db.execute("UPDATE child.media_cleanup SET available_at=now() WHERE child_id=%s", (child,))


def test_child_scope_and_retry_after_partial_minio_removal(env, minio, monkeypatch):
    connect = connector(env)
    child = env.child
    media = f"diary/{child}/"
    avatar = f"avatars/child/{child}/{uuid4().hex}.jpg"
    photo, video, shared = f"{media}{uuid4()}.jpg", f"{media}{uuid4()}.mp4", f"{media}{uuid4()}.png"
    other = uuid4()
    protected = [shared, f"diary/{other}/{uuid4()}.jpg", f"avatars/account/{env.owner}/{uuid4().hex}.jpg"]
    for key in [avatar, photo, video, *protected]:
        put(key)
    with connect() as db:
        db.execute("UPDATE child.children SET avatar_url=%s WHERE id=%s", (avatar, child))
        db.execute(
            "INSERT INTO child.children (id,owner_user_id,full_name,date_of_birth,gender) "
            "VALUES (%s,%s,'Fixture','2025-01-01','female')", (other, env.owner),
        )
        entry = db.execute(
            "INSERT INTO diary.diary_entries (child_id,author_id,entry_date) VALUES (%s,%s,current_date) RETURNING id",
            (other, env.owner),
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO diary.diary_media (entry_id,media_type,storage_key,status) VALUES (%s,'image',%s,'ready')",
            (entry, shared),
        )
    try:
        result = delete_child(child, env.owner, connect)
        assert (result["mediaCleanupStatus"], result["aiCleanupStatus"]) == ("pending", "pending")
        assert inspect_task(connect, child)["status"] == "pending"
        remove = storage.remove_required
        removed = []

        def lose_response(key):
            remove(key)
            removed.append(key)
            raise storage.StorageError("synthetic timeout")

        storage._internal.cache_clear()
        try:
            with monkeypatch.context() as scoped:
                scoped.setattr(settings, "minio_endpoint", "127.0.0.1:1")
                assert media_cleanup.deliver_one(connect)
        finally:
            storage._internal.cache_clear()
        assert inspect_task(connect, child)["status"] == "failed"
        make_due(connect, child)
        with monkeypatch.context() as scoped:
            scoped.setattr(storage, "remove_required", lose_response)
            assert media_cleanup.deliver_one(connect)
        assert len(removed) == 1 and inspect_task(connect, child)["status"] == "failed"
        storage.remove_required(removed[0])
        make_due(connect, child)

        abandoned = subprocess.run(
            [sys.executable, "-c", """
import os
import psycopg
from psycopg.rows import dict_row
from app.features.children import media_cleanup
from app.shared import storage

def connect():
    return psycopg.connect(os.environ["SHARING_TEST_DATABASE_URL"], row_factory=dict_row)

def terminate_after_claim(prefix):
    os._exit(75)

storage.list_prefix = terminate_after_claim
media_cleanup.deliver_one(connect)
"""],
            check=False,
            timeout=10,
        )
        assert abandoned.returncode == 75
        assert inspect_task(connect, child)["lease_id"] is not None
        assert not media_cleanup.deliver_one(connect)
        make_due(connect, child)
        assert media_cleanup.deliver_one(connect)
        assert inspect_task(connect, child)["status"] == "done"
        assert not media_cleanup.deliver_one(connect)
        assert storage.list_prefix(media) == [shared]
        assert not storage.list_prefix(f"avatars/child/{child}/")
        assert all(storage.read(key, 100) == b"synthetic-fixture" for key in protected)
    finally:
        for key in [avatar, photo, video, *protected]:
            storage.remove_required(key)
        with connect() as db:
            db.execute("DELETE FROM child.media_cleanup WHERE child_id=%s", (child,))
            db.execute("DELETE FROM child.children WHERE id=%s", (other,))


def test_upload_and_delete_serialize_on_child_lock(env, minio, monkeypatch):
    connect = connector(env)
    child = env.child
    route = f"/children/{child}/diary/entries/race"
    client = env.as_(env.owner)
    assert client.put(route, json={"date": "2026-01-01T00:00:00", "note": "Fixture"}).status_code == 200
    media_id = uuid4()
    base = f"http://{settings.minio_endpoint}"
    started, release, deleting = Event(), Event(), Event()
    real_put = storage.put

    def delayed_put(*args):
        started.set()
        assert release.wait(10)
        return real_put(*args)

    def discard_child():
        @contextmanager
        def observed_connect():
            with connect() as db:
                deleting.set()
                yield db

        return delete_child(child, env.owner, observed_connect)

    def upload():
        upload = UploadFile(BytesIO(b"fixture-video"), filename="fixture.mp4", size=13)
        return diary.upload_media(
            env.conn, child, "race", media_id, upload, base, image_max_mb=1, video_max_mb=1,
        )

    monkeypatch.setattr(storage, "put", delayed_put)
    with ThreadPoolExecutor(max_workers=2) as executor:
        sending = executor.submit(upload)
        try:
            assert started.wait(10)
            removing = executor.submit(discard_child)
            assert deleting.wait(10)
            # A third session observes the row lock while the upload is paused.
            with connect() as db:
                assert db.execute(
                    "SELECT id FROM child.children WHERE id=%s FOR UPDATE SKIP LOCKED", (child,)
                ).fetchone() is None
                assert inspect_task(connect, child) is None
        finally:
            release.set()
        assert str(sending.result(timeout=10)["id"]) == str(media_id)
        assert removing.result(timeout=10)["mediaCleanupStatus"] == "pending"
    assert media_cleanup.deliver_one(connect)
    assert not storage.list_prefix(f"diary/{child}/")
    files = {"file": ("late.mp4", b"synthetic", "video/mp4")}
    assert client.put(f"{route}/media/{uuid4()}", files=files).status_code == 404
    with connect() as db:
        db.execute("DELETE FROM child.media_cleanup WHERE child_id=%s", (child,))


def test_presigned_ttl_range_expiry_and_access(env, minio, monkeypatch):
    child = env.child
    base = f"http://{settings.minio_endpoint}"
    monkeypatch.setattr(settings, "minio_public_url", base)
    invited = env.invite(env.email[env.invitee], diary="view").json()["id"]
    env.as_(env.invitee).post(f"/api/v1/sharing/invitations/{invited}/accept")
    route = f"/children/{child}/diary/entries/ttl"
    client = env.as_(env.owner)
    assert client.put(route, json={"date": "2026-01-01T00:00:00", "note": "Fixture"}).status_code == 200
    media_id = uuid4()
    photo_id = uuid4()
    path = f"{route}/media/{media_id}"
    assert client.put(path, files={"file": ("x.mp4", b"0123456789", "video/mp4")}).status_code == 200
    assert client.put(
        f"{route}/media/{photo_id}", files={"file": ("x.png", b"synthetic-image", "image/png")},
    ).status_code == 200
    try:
        reader = env.as_(env.invitee)
        url = reader.get(f"{path}/url").json()["url"]
        assert parse_qs(urlsplit(url).query)["X-Amz-Expires"] == ["300"]
        assert httpx.get(url, headers={"Range": "bytes=1-3"}).content == b"123"
        photo_url = reader.get(f"{route}/media/{photo_id}/url").json()["url"]
        assert httpx.get(photo_url).content == b"synthetic-image"
        key = f"diary/{child}/{media_id}.mp4"
        expired = storage._public(base).get_presigned_url(
            "GET", settings.minio_bucket, key,
            expires=timedelta(minutes=5), request_date=datetime.now(timezone.utc) - timedelta(minutes=6),
        )
        assert httpx.get(expired).status_code == 403
        assert env.as_(env.invitee).get(f"{path}/url").status_code == 200
        roster = f"/api/v1/children/{child}/sharing"
        member = env.as_(env.owner).get(roster).json()["members"][0]["id"]
        assert env.as_(env.owner).delete(f"{roster}/members/{member}").is_success
        assert env.as_(env.invitee).get(f"{path}/url").status_code == 404
        assert httpx.get(url).status_code == 200
    finally:
        storage.remove_required(f"diary/{child}/{media_id}.mp4")
        storage.remove_required(f"diary/{child}/{photo_id}.png")


def test_explicit_retention_purge_keeps_pending_cleanup_requests(env):
    connect = connector(env)
    child = env.child
    delete_child(child, env.owner, connect)
    with connect() as db:
        db.execute("UPDATE child.children SET deleted_at = now() - interval '31 days' WHERE id=%s", (child,))
        assert db.execute(
            "SELECT child.purge_deleted_children(interval '30 days') AS rows"
        ).fetchone()["rows"] == 1
        assert db.execute("SELECT id FROM child.children WHERE id=%s", (child,)).fetchone() is None
        for table in ("child.ai_cleanup", "child.media_cleanup"):
            assert db.execute(f"SELECT status FROM {table} WHERE child_id=%s", (child,)).fetchone()["status"] == "pending"
        db.rollback()
