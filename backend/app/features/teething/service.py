"""Business rules and transactions for primary-teeth records."""

import datetime as dt
import re
from uuid import UUID

from psycopg2.extensions import connection as Connection

from app.shared.change_log_repository import log_change as _audit
from app.shared.entities import ChildDataChangeLog

from . import repository
from .entities import ChildTooth, ChildToothVersion

SCOPE = "teething"


class InvalidToothRecord(Exception):
    """A tooth code or eruption date is invalid."""


class ToothVersionConflict(Exception):
    """The current record differs from the version sent by the client."""

    def __init__(self):
        super().__init__("Dữ liệu răng đã thay đổi. Vui lòng tải lại trước khi lưu.")


def user_today(timezone_offset_minutes: int, now: dt.datetime | None = None) -> dt.date:
    """Calendar date from the mobile device's current UTC offset."""
    return (
        (now or dt.datetime.now(dt.timezone.utc))
        + dt.timedelta(minutes=timezone_offset_minutes)
    ).date()


def list_records(conn: Connection, child_id: UUID, *, repo=repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_records(cur, child_id)


def upsert_record(
    conn: Connection,
    child: dict,
    user_id: UUID,
    tooth_code: str,
    erupted_on: dt.date,
    timezone_offset_minutes: int = 0,
    today: dt.date | None = None,
    expected_version: UUID | None = None,
    note: str | None = None,
    note_provided: bool = False,
    *,
    repo=repository,
) -> dict:
    _validate_code(tooth_code)
    if erupted_on < child["date_of_birth"] or erupted_on > (
        today or user_today(timezone_offset_minutes)
    ):
        raise InvalidToothRecord("Ngày mọc không hợp lệ")

    entry = ChildTooth(
        child["id"], tooth_code, erupted_on, note=note,
        created_by=user_id if expected_version is None else None,
        updated_by=user_id, version=expected_version,
    )
    with conn, conn.cursor() as cur:
        if not repo.reference_exists(cur, tooth_code):
            raise InvalidToothRecord("Mã răng sữa không hợp lệ")
        if expected_version is None:
            row = repo.insert(cur, entry)
        else:
            row = repo.update(cur, entry, note_provided=note_provided)
        if row is None:
            raise ToothVersionConflict

        _audit(
            cur,
            ChildDataChangeLog(
                entry.child_id, user_id, SCOPE, "child_tooth", row["id"],
                "create" if expected_version is None else "update",
                {
                    "toothCode": tooth_code,
                    "eruptedOn": erupted_on.isoformat(),
                    **({"note": row["note"]} if note_provided else {}),
                },
            ),
        )
        return row


def delete_record(
    conn: Connection,
    child_id: UUID,
    user_id: UUID,
    tooth_code: str,
    expected_version: UUID | None = None,
    *,
    repo=repository,
) -> None:
    _validate_code(tooth_code)
    target = ChildToothVersion(child_id, tooth_code, expected_version)
    with conn, conn.cursor() as cur:
        row = repo.delete(cur, target)
        if row is not None:
            _audit(cur, ChildDataChangeLog(
                child_id, user_id, SCOPE, "child_tooth", row["id"], "delete", {"toothCode": tooth_code},
            ))
        elif repo.exists(cur, child_id, tooth_code):
            raise ToothVersionConflict


def _validate_code(tooth_code: str) -> None:
    if re.fullmatch(r"[5-8][1-5]", tooth_code) is None:
        raise InvalidToothRecord("Mã răng sữa không hợp lệ")
