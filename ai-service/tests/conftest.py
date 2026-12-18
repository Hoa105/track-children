import datetime as dt
from dataclasses import asdict
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.insights.entities import DiaryVideoInsight, InsightClaim
from app.schemas.insight import NewInsight


class MemoryInsightStore:
    """InsightStore trong bộ nhớ, cùng hành vi với PgInsightStore."""

    def __init__(self):
        self.rows: dict[uuid.UUID, dict] = {}

    def create(self, entry: DiaryVideoInsight) -> dict:
        row = {
            **asdict(entry),
            "id": uuid.uuid4(),
            "run_after": dt.datetime.now(dt.timezone.utc),
            "created_at": dt.datetime.now(dt.timezone.utc),
        }
        self.rows[row["id"]] = row
        return dict(row)

    def get(self, insight_id):
        row = self.rows.get(insight_id)
        return dict(row) if row else None

    def get_many(self, insight_ids):
        return [dict(self.rows[i]) for i in insight_ids if i in self.rows]

    def claim_next(self, claim: InsightClaim = InsightClaim()):
        now = dt.datetime.now(dt.timezone.utc)
        for row in sorted(self.rows.values(), key=lambda r: r["created_at"]):
            if row["status"] == "pending" and row["run_after"] <= now:
                row.update(status=claim.status, attempts=row["attempts"] + 1)
                return dict(row)
        return None

    def requeue_stale(self, target):
        return 0

    def _finish(self, insight_id, **fields):
        self.rows[insight_id].update(finished_at=dt.datetime.now(dt.timezone.utc), **fields)

    def complete(self, outcome):
        self._finish(outcome.id, status="done", result=outcome.result, evidence=outcome.evidence,
                     video_seconds=outcome.video_seconds, llm_model=outcome.llm_model,
                     prompt_version=outcome.prompt_version, usage=outcome.usage,
                     kdst_assessment=outcome.kdst_assessment)

    def reject(self, outcome):
        self._finish(outcome.id, status="rejected", message=outcome.message,
                     video_seconds=outcome.video_seconds)

    def retry_later(self, outcome):
        self.rows[outcome.id].update(status="pending", error=outcome.error, run_after=outcome.run_after)

    def retry_failed(self, retry):
        row = self.rows.get(retry.id)
        if (row is None or row["child_id"] != retry.child_id or row["status"] != "failed"
                or row["video_path"] is not None or row["finished_at"] != retry.finished_at):
            return None
        now = dt.datetime.now(dt.timezone.utc)
        row.update(status="pending", attempts=0, requested_by=retry.requested_by,
                   video_path=retry.video_path, consented_at=now, created_at=now, run_after=now,
                   started_at=None, finished_at=None, error=None, message=None)
        return dict(row)

    def fail(self, outcome):
        self._finish(outcome.id, status="failed", error=outcome.error, message=outcome.message)

    def clear_video(self, target):
        self.rows[target.id]["video_path"] = None

    def delete_for_child(self, target):
        paths = []
        for key, row in list(self.rows.items()):
            if row["child_id"] == target.child_id:
                if row["video_path"]:
                    paths.append(row["video_path"])
                del self.rows[key]
        return paths

    def acknowledge_deleted_video(self, target, path):
        pass


class MemoryReviewStore:
    """ReviewStore trong bộ nhớ, cùng hành vi với PgReviewStore."""

    def __init__(self):
        self.rows: dict[uuid.UUID, dict] = {}

    def create(self, review):
        row = {
            **asdict(review),
            "id": uuid.uuid4(),
            "created_at": dt.datetime.now(dt.timezone.utc),
            "insight_ids": list(review.insight_ids),
        }
        self.rows[row["id"]] = row
        return dict(row)

    def find(self, child_id, insight_ids, prompt_version):
        for row in self.rows.values():
            if (row["child_id"], row["insight_ids"], row["prompt_version"]) == (
                    child_id, list(insight_ids), prompt_version):
                return dict(row)
        return None

    def get(self, review_id):
        row = self.rows.get(review_id)
        return dict(row) if row else None

    def list_for_child(self, child_id, activity_ref=None):
        rows = [r for r in self.rows.values() if r["child_id"] == child_id
                and (activity_ref is None or r["activity_ref"] == activity_ref)]
        return sorted(rows, key=lambda r: r["created_at"], reverse=True)

    def delete_for_child(self, target):
        self.rows = {k: r for k, r in self.rows.items() if r["child_id"] != target.child_id}


def write_video(path: Path, seconds: float, brightness: int = 160, fps: int = 10,
                size=(320, 240)) -> Path:
    """Video tổng hợp: nền xám + hình chữ nhật di chuyển."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(round(seconds * fps)):
        frame = np.full((size[1], size[0], 3), brightness, dtype=np.uint8)
        x = (i * 7) % (size[0] - 40)
        cv2.rectangle(frame, (x, 100), (x + 40, 160), (30, 90, 200), -1)
        writer.write(frame)
    writer.release()
    return path


def new_insight(group="gross_motor", metrics=None, note="", kdst_item=None) -> NewInsight:
    return NewInsight.model_validate({
        "childId": str(uuid.uuid4()),
        "requestedBy": str(uuid.uuid4()),
        "consentedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "context": {
            "activity": {
                "id": "g0-9",
                "title": "Nhảy tại chỗ hai chân",
                "group": group,
                "ageFromMonths": 20,
                "ageToMonths": 30,
                "guide": [{"title": "Cùng bé thực hiện", "text": "Ba mẹ làm mẫu rồi mời bé nhảy."}],
                "kdstItem": kdst_item,
            },
            "criteria": {"name": "Vận động thô", "focus": ["Tư thế", "Thăng bằng"], "avoid": []},
            "childAgeMonths": 24,
            "parentNote": note,
            "metrics": metrics if metrics is not None else ["jump_count"],
        },
    })


@pytest.fixture
def store():
    return MemoryInsightStore()


@pytest.fixture
def review_store():
    return MemoryReviewStore()
