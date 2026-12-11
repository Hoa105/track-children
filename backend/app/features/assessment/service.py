"""Parent assessment workflow using published revisions and immutable results."""

import datetime as dt
import hashlib
import json
from enum import Enum, auto

from . import content, repository
from .entities import Assessment, AssessmentAnswer, AssessmentQuestion, AssessmentResult
from .schemas import AssessmentAttempt
from .result_presenter import build_result_view_model
from .rule_engine import AGE_MONTHS, add_calendar_months, evaluate


class AssessmentErrorKind(Enum):
    NOT_FOUND = auto()
    CONFLICT = auto()
    UNAVAILABLE = auto()
    INVALID = auto()


class AssessmentError(Exception):
    def __init__(self, kind: AssessmentErrorKind, message: str):
        super().__init__(message)
        self.kind = kind


def today(offset=420):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=offset)).date()


def age_for(birth, day):
    if day < birth or day >= add_calendar_months(birth, 61):
        return None
    return next((month for month in reversed(AGE_MONTHS)
                 if add_calendar_months(birth, month) <= day), None)


def _attempt(repo, cur, child_id, attempt_id, *, lock=False):
    found = repo.get_attempt(cur, child_id, attempt_id, lock=lock)
    if found is None:
        raise AssessmentError(AssessmentErrorKind.NOT_FOUND, "Không tìm thấy nội dung")
    return found


def _serialize(repo, cur, attempt, age, current_age) -> AssessmentAttempt:
    answers = repo.answers(cur, attempt.id)
    result = repo.result_view(cur, attempt.id)
    questions = (result["question_snapshot"] if result is not None
                 else repo.questions(cur, attempt.id))
    return AssessmentAttempt(
        id=attempt.id,
        age_months=age,
        status=attempt.status,
        started_at=attempt.started_at,
        completed_at=attempt.completed_at,
        version=attempt.update_version,
        answers=answers,
        regression=attempt.regression_response,
        caregiver_concern=attempt.caregiver_concern,
        editable=attempt.status == "in_progress" and age == current_age,
        questions=questions,
        result=result,
    )


def overview(conn, child, offset=420, *, repo=repository):
    day = today(offset)
    birth = child["date_of_birth"]
    child_id = child["id"]
    age = age_for(birth, day)
    with conn.cursor() as cur:
        weeks = repo.gestational_weeks(cur, child_id)
        question_set = repo.published_set(cur, age)
        drafts = repo.in_progress_attempts(cur, child_id)
        draft = next((item for item in drafts if item["age_months"] == age), None)
        completed = repo.completed_attempts(cur, child_id)
        return {
            "age_months": age,
            "today": day,
            "can_edit": child.get("access") == "edit",
            "completed_milestones": sorted({item["age_months"] for item in completed}),
            "latest_completed": next((item for item in completed if item["age_months"] == age), None),
            "guidance_required": bool(weeks and weeks < 37 and day < add_calendar_months(birth, 24)),
            "set": dict(question_set) if question_set and question_set["count"] else None,
            "draft": _serialize(repo, cur, *_attempt(repo, cur, child_id, draft["id"]), age) if draft else None,
            "past_drafts": [item for item in drafts if item["age_months"] != age],
            "milestones": [
                {
                    "age_months": month,
                    "opens_on": add_calendar_months(birth, month),
                    "closes_on": add_calendar_months(birth, next_month),
                }
                for month, next_month in zip(AGE_MONTHS, (*AGE_MONTHS[1:], 61))
            ],
        }


def load(conn, child, attempt_id, offset=420, *, repo=repository) -> AssessmentAttempt:
    with conn.cursor() as cur:
        attempt, age = _attempt(repo, cur, child["id"], attempt_id)
        return _serialize(repo, cur, attempt, age, age_for(child["date_of_birth"], today(offset)))


def history(conn, child, age=None, offset=0, limit=20, *, repo=repository):
    with conn.cursor() as cur:
        rows = repo.history(cur, child["id"], age, offset, limit + 1)
        return {"items": rows[:limit], "has_more": len(rows) > limit}


def start(conn, child, user_id, attempt_id, guidance=False, offset=420, *, repo=repository) -> AssessmentAttempt:
    child_id = child["id"]
    birth = child["date_of_birth"]
    with conn, conn.cursor() as cur:
        repo.lock_child(cur, child_id)
        prior_child_id = repo.attempt_child(cur, attempt_id)
        if prior_child_id is not None:
            if prior_child_id != child_id:
                raise AssessmentError(AssessmentErrorKind.NOT_FOUND, "Không tìm thấy bài đánh giá")
            attempt, age = _attempt(repo, cur, child_id, attempt_id)
            return _serialize(repo, cur, attempt, age, age_for(birth, today(offset)))

        state = overview(conn, child, offset, repo=repo)
        age = state["age_months"]
        if age is None:
            raise AssessmentError(AssessmentErrorKind.CONFLICT, "Hiện chưa có mốc đánh giá phù hợp với tuổi của bé")
        if state["guidance_required"] and not guidance:
            raise AssessmentError(AssessmentErrorKind.CONFLICT, "Cần xác nhận hướng dẫn của nhân viên y tế về cách dùng tuổi cho trẻ sinh non")
        if state["draft"]:
            return state["draft"]
        if not state["set"]:
            raise AssessmentError(AssessmentErrorKind.UNAVAILABLE, "Chưa có bộ câu hỏi đang xuất bản cho mốc này")

        qs = repo.lock_question_set(cur, state["set"]["id"])
        if qs is None:
            raise AssessmentError(AssessmentErrorKind.NOT_FOUND, "Không tìm thấy nội dung")
        if not qs["is_active"] or qs["deleted_at"] or qs["status"] != "published":
            raise AssessmentError(AssessmentErrorKind.CONFLICT, "Bộ câu hỏi vừa thay đổi. Vui lòng tải lại")
        items = repo.lock_published_skills(cur, qs["id"])
        if not items:
            raise AssessmentError(AssessmentErrorKind.UNAVAILABLE, "Bộ câu hỏi chưa có nội dung hiển thị")
        for item in items:
            revision = repo.content_revision(cur, item["id"], item["published_revision"])
            if revision is None:
                raise AssessmentError(AssessmentErrorKind.NOT_FOUND, "Không tìm thấy nội dung")
            if content.revision_blockers(item, revision):
                raise AssessmentError(AssessmentErrorKind.UNAVAILABLE, "Nội dung bộ câu hỏi chưa sẵn sàng. Vui lòng thử lại sau")

        repo.insert_attempt(cur, Assessment(attempt_id, child_id, user_id, qs["id"], birth))
        for order, item in enumerate(items):
            repo.insert_question(
                cur, AssessmentQuestion(attempt_id, item["id"], item["published_revision"], order),
            )
        return _serialize(repo, cur, *_attempt(repo, cur, child_id, attempt_id), age)


def _require_editable(attempt, age, child, offset):
    if attempt.status != "in_progress":
        raise AssessmentError(AssessmentErrorKind.CONFLICT, "Bài đã hoàn thành, chỉ có thể xem lại")
    if age_for(child["date_of_birth"], today(offset)) != age:
        raise AssessmentError(AssessmentErrorKind.CONFLICT, "Bé đã sang mốc mới. Bài cũ được giữ để xem; hãy bắt đầu bài ở mốc hiện tại")


def save(conn, child, attempt_id, body, offset=420, *, repo=repository) -> AssessmentAttempt:
    child_id = child["id"]
    with conn, conn.cursor() as cur:
        attempt, age = _attempt(repo, cur, child_id, attempt_id, lock=True)
        _require_editable(attempt, age, child, offset)
        if attempt.update_version != body.expected_version:
            raise AssessmentError(AssessmentErrorKind.CONFLICT, "Bài đã thay đổi trên thiết bị khác. Tải lại đáp án trước khi lưu")
        question_ids = {item["code"]: item["id"] for item in repo.questions(cur, attempt_id)}
        if not body.answers.keys() <= question_ids.keys():
            raise AssessmentError(AssessmentErrorKind.INVALID, "Có câu trả lời không thuộc bài đánh giá")
        for code, answer in body.answers.items():
            repo.upsert_answer(cur, AssessmentAnswer(attempt_id, question_ids[code], answer))
        repo.update_responses(cur, attempt.with_responses(body.regression, body.caregiver_concern))
        return _serialize(repo, cur, *_attempt(repo, cur, child_id, attempt_id), age)


def complete(conn, child, attempt_id, version, offset=420, *, repo=repository) -> AssessmentAttempt:
    child_id = child["id"]
    with conn, conn.cursor() as cur:
        attempt, age = _attempt(repo, cur, child_id, attempt_id, lock=True)
        if attempt.status == "completed":
            return _serialize(repo, cur, attempt, age, age)

        _require_editable(attempt, age, child, offset)
        if attempt.update_version != version:
            raise AssessmentError(AssessmentErrorKind.CONFLICT, "Bài đã thay đổi. Tải lại trước khi hoàn thành")
        current = _serialize(repo, cur, attempt, age, age)
        questions = current.questions
        regression = attempt.regression_response
        concern = attempt.caregiver_concern
        if len(current.answers) != len(questions) or not regression or not concern:
            raise AssessmentError(AssessmentErrorKind.INVALID, "Trả lời đủ các kỹ năng và hai câu hỏi bổ sung trước khi xem kết quả")

        fingerprint = hashlib.sha256(
            json.dumps([(str(item["id"]), item["revision"]) for item in questions]).encode()
        ).hexdigest()
        engine = evaluate(
            expected_question_ids=[item["code"] for item in questions],
            answers=current.answers,
            regression=regression,
            caregiver_concern=concern,
            question_set_age_months=age,
            question_set_version=fingerprint,
            domain_by_question={item["code"]: item["domain"] for item in questions},
        )
        skills = {
            item["code"]: {**item["payload"], "app_domain": item["domain"], "age_months": age,
                           "domain_label": item.get("domain_label")}
            for item in questions
        }
        view = build_result_view_model(
            step1_result=engine, regression=regression, concern=concern, skills_by_id=skills,
        )
        view["release_status"] = "published"
        view["question_snapshot"] = json.loads(json.dumps(questions, default=str))
        result = AssessmentResult(
            assessment_id=attempt_id,
            rules_version=engine["rules_version"],
            question_set_version=fingerprint,
            skill_content_versions={item["code"]: item["revision"] for item in questions},
            engine_snapshot=engine,
            view_snapshot=view,
            snapshot_schema_version=view["schema_version"],
            idempotency_key=str(attempt_id),
        )
        repo.insert_result(cur, result)
        repo.update_completed(cur, attempt.complete())
        return _serialize(repo, cur, *_attempt(repo, cur, child_id, attempt_id), age)
