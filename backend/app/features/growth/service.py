from datetime import datetime, time as day_time, timedelta, timezone

from app.core.database import transaction
from . import repository as repo
from .entities import (
    GrowthEvaluationsForChild,
    GrowthEvaluationsForMeasurements,
    GrowthMeasurement,
    GrowthMeasurementRemoval,
)
from .errors import GrowthError

TZ = timezone(timedelta(hours=7))


def today():
    return datetime.now(TZ).date()


def validate_day(day, birth):
    if day < birth or day > today():
        raise GrowthError(
            422, "INVALID_DATE", {"measuredOn": "Must be between birth date and today"}
        )


def public_child(profile):
    return {
        "id": str(profile["id"]),
        "fullName": profile["full_name"],
        "dateOfBirth": profile["date_of_birth"],
        "sex": profile["gender"],
        "growthAccess": profile["growth_access"],
    }


def measurement(row, profile):
    return {
        "id": str(row["id"]),
        "metric": row["metric"],
        "value": float(row["value"]),
        "unit": "kg" if row["metric"] == "weight" else "cm",
        "measuredOn": row["measured_on"],
        "measuredAt": row["measured_at"],
        "ageDays": (row["measured_on"] - profile["date_of_birth"]).days,
        "measurePosition": row["measure_position"],
        "note": row["note"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def common(state):
    return {
        "meta": state["meta"],
        "child": public_child(state["profile"]),
        "scope": state["scope"],
    }


def save(child_id, user_id, day, body, *, persistence=repo, transaction_factory=transaction):
    changed = []
    overwritten = []
    with transaction_factory() as db:
        profile = persistence.child(db, child_id, user_id, edit=True, lock=True)
        validate_day(day, profile["date_of_birth"])
        if body.measuredAt and (
            body.measuredAt.astimezone(TZ).date() != day
            or body.measuredAt > datetime.now(timezone.utc)
        ):
            raise GrowthError(
                422,
                "INVALID_DATE",
                {"measuredAt": "Must match business day and not be future"},
            )
        for field, metric in [
            ("weightKg", "weight"),
            ("height", "height"),
            ("headCircumferenceCm", "head_circumference"),
        ]:
            if field not in body.model_fields_set:
                continue
            item = getattr(body, field)
            value = item.value if metric == "height" else item
            pos = item.measurePosition if metric == "height" else None
            old = persistence.get_measurement_for_day(db, child_id, metric, day)
            if old:
                overwritten.append(metric)
            note = (
                body.note
                if "note" in body.model_fields_set
                else old["note"] if old else None
            )
            timestamp = body.measuredAt or (
                old["measured_at"] if old else datetime.combine(day, day_time(), TZ)
            )
            if old and (
                old["value"],
                old["measure_position"],
                old["note"],
                old["measured_at"],
            ) == (value, pos, note, timestamp):
                continue
            entry = GrowthMeasurement(child_id, metric, value, day, timestamp, pos, user_id, note)
            measurement_id = persistence.upsert_for_day(db, entry)
            if not old or old["value"] != value or old["measure_position"] != pos:
                persistence.invalidate(db, GrowthEvaluationsForMeasurements((measurement_id,)))
            changed.append(metric)

        day_rows = persistence.measurements_for_day(db, child_id, day)

    return {
        "measurementSaved": True,
        "changedMetrics": changed,
        "overwrittenMetrics": overwritten,
        "day": {
            "meta": {"schemaVersion": "1"},
            "child": public_child(profile),
            "measuredOn": day,
            "measurements": [measurement(r, profile) for r in day_rows],
        },
    }


def delete(child_id, user_id, measurement_id, *, persistence=repo, transaction_factory=transaction):
    with transaction_factory() as db:
        persistence.child(db, child_id, user_id, edit=True, lock=True)
        if not persistence.soft_delete_measurement(db, GrowthMeasurementRemoval(child_id, measurement_id)):
            raise GrowthError(404, "RESOURCE_NOT_FOUND")
        persistence.invalidate(db, GrowthEvaluationsForMeasurements((measurement_id,)))
        # A deleted neighbour may change the preferred pair of another weight.
        persistence.invalidate_for_child(db, GrowthEvaluationsForChild(child_id))
