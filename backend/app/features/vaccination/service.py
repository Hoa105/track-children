"""Vaccination business logic (F05.2 sổ tiêm của bé, F16.1 danh mục & lịch tiêm).

Ngày dự kiến của từng mũi do mobile tính (theo ngày sinh, mũi trước đã tiêm,
lần lặp); backend lưu lịch tham chiếu và sổ tiêm.
"""

import datetime as dt
from dataclasses import fields
from uuid import UUID

from fastapi import HTTPException, status
from psycopg2 import errors
from psycopg2.extensions import connection as Connection

from app.features.vaccination.schema import (
    AdminProductCreate,
    AdminProductUpdate,
    AdminScheduleCreate,
    AdminScheduleUpdate,
    AdminVaccineCreate,
    AdminVaccineUpdate,
    VaccinationRecord,
)
from app.shared.audit import audit as _audit

from app.shared.change_log_repository import log_change
from app.shared.entities import ChildDataChangeLog

from . import admin_repository, repository
from .entities import (
    ChildVaccination, ChildVaccinePlan, VaccinationForChild, VaccinePlanForChild,
    Vaccine, VaccineProduct, VaccineSchedule,
)


class InvalidVaccination(Exception):
    """Invalid mobile vaccination record or tracking plan."""


SCOPE = "vaccination"
OCCURRENCE_SEPARATOR = "@"  # mũi lặp lại: "flu-yearly@2" = lần nhắc thứ 2


def split_dose_ref(ref: str) -> tuple[str, int]:
    """'flu-yearly@2' -> ('flu-yearly', 2); 'bcg' -> ('bcg', 0)."""
    code, _, occurrence = ref.partition(OCCURRENCE_SEPARATOR)
    if not occurrence:
        return code, 0
    if not occurrence.isdigit() or not 1 <= int(occurrence) <= 100:
        raise InvalidVaccination(f"Lần lặp không hợp lệ: {ref}")
    return code, int(occurrence)


def get_schedule(conn: Connection, *, repo=repository) -> dict:
    with conn.cursor() as cur:
        return repo.get_schedule(cur)


def list_child_vaccinations(conn: Connection, child_id: UUID, *, repo=repository) -> list[dict]:
    with conn.cursor() as cur:
        rows = repo.list_records(cur, child_id)
    return [row for row in rows if row["date"] is not None]


def _validate_dates(records: list[VaccinationRecord], dob: dt.date, today: dt.date) -> None:
    ids: set[str] = set()
    for record in records:
        if record.id in ids:
            raise InvalidVaccination("Mũi tiêm bị trùng")
        ids.add(record.id)
        if record.date < dob or (record.given and record.date > today):
            raise InvalidVaccination(f"Ngày tiêm không hợp lệ: {record.id}")
        if record.scheduled_date is not None and record.scheduled_date < dob:
            raise InvalidVaccination(f"Ngày hẹn không hợp lệ: {record.id}")


def save_child_vaccinations(
    conn: Connection,
    child: dict,
    user_id: UUID,
    records: list[VaccinationRecord],
    today: dt.date | None = None,
    *,
    repo=repository,
    audit_change=log_change,
) -> list[dict]:
    _validate_dates(records, child["date_of_birth"], today or dt.date.today())
    child_id = child["id"]
    with conn, conn.cursor() as cur:
        refs = {record.id: split_dose_ref(record.id) for record in records if not record.custom}
        schedules = repo.find_schedules(cur, {code for code, _ in refs.values()}) if refs else {}
        unknown = sorted(
            ref for ref, (code, occurrence) in refs.items()
            if code not in schedules or (occurrence > 0 and schedules[code]["repeat_every_months"] is None)
        )
        if unknown:
            raise InvalidVaccination(f"Mũi không có trong lịch tiêm: {', '.join(unknown)}")

        codes = [record.product for record in records if record.product]
        products = repo.find_products(cur, codes) if codes else {}
        saved_ids = []
        for record in records:
            schedule_code, occurrence = refs.get(record.id, (None, 0))
            schedule = schedules.get(schedule_code)
            product_id = None
            if record.product:
                product = products.get(record.product)
                if product is None or (schedule and product["vaccine_id"] != schedule["vaccine_id"]):
                    raise InvalidVaccination(f"Sản phẩm không thuộc vắc xin của mũi {record.id}")
                product_id = product["id"]

            given = record.given
            entry = ChildVaccination(
                child_id=child_id,
                status="done" if given else "planned",
                created_by=user_id,
                updated_by=user_id,
                schedule_id=schedule["id"] if schedule else None,
                occurrence=occurrence,
                client_ref=record.id if record.custom else None,
                group_ref=record.group_id if record.custom else None,
                custom_name=(record.name or "").strip() if record.custom else None,
                custom_disease=(record.prevents or "").strip() or None if record.custom else None,
                dose_label=(record.dose_label or "").strip() or None if record.custom else None,
                product_id=product_id,
                vaccinated_at=record.date if given else None,
                scheduled_date=record.scheduled_date if given else record.date,
                place=record.place.strip() or None if given else None,
                appointment_place=((record.appointment_place or "") if given else record.place).strip() or None,
                reaction_note=record.reaction.strip() or None if given else None,
                note=record.note.strip() or None,
            )
            if record.custom:
                row = repo.upsert_custom_record(cur, entry)
            else:
                row = repo.upsert_scheduled_record(cur, entry)
            saved_ids.append(row["id"])
            audit_change(cur, ChildDataChangeLog(
                child_id, user_id, SCOPE, "child_vaccination", row["id"],
                "create" if row["inserted"] else "update",
                record.model_dump(mode="json", by_alias=True),
            ))
        return repo.records_by_id(cur, saved_ids)


def delete_child_vaccination(
    conn: Connection, child_id: UUID, user_id: UUID, ref: str, *,
    repo=repository, audit_change=log_change,
) -> None:
    code, occurrence = split_dose_ref(ref)
    with conn, conn.cursor() as cur:
        for row in repo.delete_record(cur, VaccinationForChild(child_id, ref, code, occurrence)):
            audit_change(cur, ChildDataChangeLog(
                child_id, user_id, SCOPE, "child_vaccination", row["id"], "delete", {"id": ref},
            ))


def get_child_plans(conn: Connection, child_id: UUID, *, repo=repository) -> dict[str, bool]:
    with conn.cursor() as cur:
        return repo.list_plans(cur, child_id)


def save_child_plans(
    conn: Connection, child_id: UUID, user_id: UUID, plans: dict[str, bool | None], *,
    repo=repository, audit_change=log_change,
) -> dict[str, bool]:
    with conn, conn.cursor() as cur:
        ids = repo.vaccine_ids(cur, plans)
        unknown = sorted(set(plans) - ids.keys())
        if unknown:
            raise InvalidVaccination(f"Vắc xin không tồn tại: {', '.join(unknown)}")
        for code, included in plans.items():
            if included is None:
                repo.delete_plan(cur, VaccinePlanForChild(child_id, ids[code]))
            else:
                repo.upsert_plan(cur, ChildVaccinePlan(child_id, ids[code], included, user_id))
        audit_change(cur, ChildDataChangeLog(
            child_id, user_id, SCOPE, "child_vaccine_plan", None, "update", {"plans": plans},
        ))
    return get_child_plans(conn, child_id, repo=repo)



# ---------------------------------------------------------------------
# Web admin: danh mục vắc xin, sản phẩm & lịch tiêm
# ---------------------------------------------------------------------
_VACCINE_COLUMNS = {
    "code", "name", "disease", "is_mandatory", "description", "is_active",
    "choice_group", "choice_option", "choice_label", "choice_default", "sort_order",
}
_PRODUCT_COLUMNS = {"vaccine_id", "code", "name", "origin", "dose_count", "note", "is_active"}
_SCHEDULE_COLUMNS = {
    "vaccine_id", "code", "dose_number", "dose_label", "age_weeks", "age_months", "offset_days",
    "age_to_days", "after_schedule_id", "min_interval_days", "repeat_every_months",
    "repeat_until_months", "is_mandatory", "note", "is_active",
}


def _age_from_days(data: dict) -> int:
    weeks = data.get("age_weeks")
    return weeks * 7 if weeks is not None else data["age_months"] * 30 + data["offset_days"]


def _require_catalog_entry(row):
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy")
    return row


def _integrity(error: Exception) -> HTTPException:
    if isinstance(error, errors.UniqueViolation):
        return HTTPException(status.HTTP_409_CONFLICT, "Mã hoặc số mũi đã tồn tại")
    if isinstance(error, errors.ForeignKeyViolation):
        return HTTPException(status.HTTP_409_CONFLICT, "Đang được sử dụng hoặc tham chiếu không tồn tại")
    return HTTPException(422, "Dữ liệu không hợp lệ")


def _create(conn, role, entity_type, model, data: dict, repo) -> dict:
    entry = model(**data)
    try:
        with conn, conn.cursor() as cur:
            entry_id = repo.insert(cur, entry, data.keys())
            _audit(cur, role, "create", entity_type, entry_id, None, data)
            return _require_catalog_entry(repo.get_entry(cur, model, entry_id))
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


def _catalog_entity(model, row):
    return model(**{field.name: row[field.name] for field in fields(model) if field.name in row})


def _update(conn, role, entity_type, model, allowed, entry_id, changes: dict, repo) -> dict:
    changes = {key: value for key, value in changes.items() if key in allowed}
    try:
        with conn, conn.cursor() as cur:
            before = _require_catalog_entry(repo.get_entry(cur, model, entry_id))
            if not changes:
                return before
            if model is VaccineSchedule and changes.keys() & {"age_weeks", "age_months", "offset_days"}:
                changes["age_from_days"] = _age_from_days({**before, **changes})
            entry = _catalog_entity(model, {**before, **changes})
            repo.update(cur, entry, changes.keys())
            after = _require_catalog_entry(repo.get_entry(cur, model, entry_id))
            _audit(cur, role, "update", entity_type, entry_id, before, after)
            return after
    except (errors.IntegrityError, errors.CheckViolation) as error:
        raise _integrity(error) from None


def _check_after(conn, repo, vaccine_id: int, after_id: int | None, self_id: int | None = None) -> None:
    """Mũi trước phải cùng vắc xin và không tạo vòng."""
    if after_id is None:
        return
    with conn.cursor() as cur:
        seen = {self_id}
        current = after_id
        while current is not None:
            if current in seen:
                raise HTTPException(422, "Mũi trước tạo thành vòng lặp")
            seen.add(current)
            row = repo.schedule_link(cur, current)
            if row is None or row["vaccine_id"] != vaccine_id:
                raise HTTPException(422, "Mũi trước phải thuộc cùng vắc xin")
            current = row["after_schedule_id"]


def admin_list_vaccines(conn: Connection, *, repo=admin_repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_entries(cur, Vaccine)


def admin_create_vaccine(conn: Connection, role: str, body: AdminVaccineCreate, *, repo=admin_repository) -> dict:
    return _create(conn, role, "vaccine", Vaccine, body.model_dump(), repo)


def admin_update_vaccine(
    conn: Connection, role: str, vaccine_id: int, body: AdminVaccineUpdate, *, repo=admin_repository,
) -> dict:
    return _update(conn, role, "vaccine", Vaccine, _VACCINE_COLUMNS,
                   vaccine_id, body.model_dump(exclude_unset=True), repo)


def admin_list_products(conn: Connection, *, repo=admin_repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_entries(cur, VaccineProduct)


def admin_create_product(conn: Connection, role: str, body: AdminProductCreate, *, repo=admin_repository) -> dict:
    return _create(conn, role, "vaccine_product", VaccineProduct, body.model_dump(), repo)


def admin_update_product(
    conn: Connection, role: str, product_id: int, body: AdminProductUpdate, *, repo=admin_repository,
) -> dict:
    return _update(conn, role, "vaccine_product", VaccineProduct, _PRODUCT_COLUMNS,
                   product_id, body.model_dump(exclude_unset=True), repo)


def admin_list_schedules(conn: Connection, *, repo=admin_repository) -> list[dict]:
    with conn.cursor() as cur:
        return repo.list_entries(cur, VaccineSchedule)


def admin_create_schedule(conn: Connection, role: str, body: AdminScheduleCreate, *, repo=admin_repository) -> dict:
    data = body.model_dump()
    _check_after(conn, repo, data["vaccine_id"], data["after_schedule_id"])
    data["age_from_days"] = _age_from_days(data)
    return _create(conn, role, "vaccine_schedule", VaccineSchedule, data, repo)


def admin_update_schedule(
    conn: Connection, role: str, schedule_id: int, body: AdminScheduleUpdate, *, repo=admin_repository,
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("age_weeks") is not None:
        changes["age_months"], changes["offset_days"] = divmod(changes["age_weeks"] * 7, 30)
    if "after_schedule_id" in changes:
        with conn.cursor() as cur:
            current = _require_catalog_entry(repo.schedule_link(cur, schedule_id))
        _check_after(conn, repo, current["vaccine_id"], changes["after_schedule_id"], schedule_id)
    return _update(conn, role, "vaccine_schedule", VaccineSchedule, _SCHEDULE_COLUMNS,
                   schedule_id, changes, repo)


def admin_delete_schedule(conn: Connection, role: str, schedule_id: int, *, repo=admin_repository) -> None:
    try:
        with conn, conn.cursor() as cur:
            before = _require_catalog_entry(repo.get_entry(cur, VaccineSchedule, schedule_id))
            if before["record_count"] > 0:
                raise HTTPException(status.HTTP_409_CONFLICT, "Mũi này đã có trong sổ tiêm của trẻ — hãy ẩn thay vì xóa")
            repo.delete_schedule(cur, _catalog_entity(VaccineSchedule, before))
            _audit(cur, role, "delete", "vaccine_schedule", schedule_id, before, None)
    except errors.ForeignKeyViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, "Mũi khác đang tính từ mũi này — sửa mũi đó trước") from None


def admin_custom_dose_report(conn: Connection, *, repo=admin_repository) -> dict:
    """Thống kê ẩn danh các mũi tiêm ngoài lịch."""
    with conn.cursor() as cur:
        rows = repo.custom_dose_rows(cur)
    return {
        "items": rows,
        "total_children": rows[0]["total_children"] if rows else 0,
        "total_doses": sum(row["dose_count"] for row in rows),
    }
