"""Offline checks for the provider payload and temporary media cleanup."""

import datetime as dt
import os
import uuid

from app.insights import service
from app.llm.client import build_content
from app.llm.gemini import build_parts
from app.reviews.prompts import review_text
from app.video.frames import Frame, transcoded_path
from tests.conftest import new_insight


def test_provider_payload_contains_analysis_context_without_child_or_account_ids():
    new = new_insight(note="synthetic parent note")
    context = new.context
    context.activity.id = "synthetic-activity-id"
    context.child_age_months = 41
    frame = Frame(0.4, b"synthetic jpeg bytes", 160)
    claude = build_content(context, [frame], 4, [], None)
    gemini = build_parts(context, [frame], 4, [], None)
    review = review_text([{
        "created_at": dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc),
        "activity_group": context.activity.group,
        "activity_ref": context.activity.id,
        "context": context.model_dump(by_alias=True),
        "result": {"observations": ["synthetic observation"]},
        "child_id": new.child_id,
        "requested_by": new.requested_by,
        "full_name": "synthetic private full name",
        "date_of_birth": "2023-07-05",
    }], "Synthetic review")
    for text in (claude[0]["text"], gemini[0].text, review):
        assert "synthetic parent note" not in text and '"tuoi_be_thang"' in text
        for value in (str(new.child_id), str(new.requested_by), context.activity.id,
                      "synthetic private full name", "2023-07-05"):
            assert value not in text
    assert any(part.get("type") == "image" for part in claude)
    assert any(part.inline_data and part.inline_data.data == frame.jpeg for part in gemini)
    assert "synthetic observation" in review and "synthetic jpeg bytes" not in review


def test_restart_sweeper_preserves_pending_original_and_transcode(store, tmp_path):
    active = tmp_path / f"{uuid.uuid4()}.mp4"
    finished = tmp_path / f"{uuid.uuid4()}.mp4"
    orphan = tmp_path / f"{uuid.uuid4()}.h264.mp4"
    external = tmp_path / "manual.mp4"
    recent = tmp_path / f"{uuid.uuid4()}.mp4"
    active_transcode = transcoded_path(str(active))
    for file in (active, finished, active_transcode, orphan, external, recent):
        file.write_bytes(b"fixture")
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).timestamp()
    for file in (active, finished, active_transcode, orphan, external):
        os.utime(file, (old, old))
    service.submit(new_insight(), str(active), store)
    terminal = service.submit(new_insight(), str(finished), store)
    store.rows[terminal["id"]]["status"] = "done"
    service.sweep_orphan_videos(tmp_path, store, dt.timedelta(days=1))
    assert not orphan.exists() and not finished.exists()
    assert store.get(terminal["id"])["video_path"] is None
    assert all(file.exists() for file in (active, active_transcode, external, recent))
