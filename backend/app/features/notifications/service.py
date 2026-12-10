"""Durable inbox. Access is checked again when reading and delivering."""
from datetime import datetime, timedelta, timezone

from app.features.assessment import service as assessment
from app.features.growth.entities import GrowthReminderSetting

from . import repository
from .entities import (
    DeviceToken, DeviceTokenForUser, Notification, NotificationEvent, NotificationPreferences,
    NotificationReadSelection, ScopedNotifications,
)
from .rules import age_based_interval, assessment_stage, growth_due, effective_interval


def emit(cur, child, user, scope, key, title, body, data, *, repo=repository):
    entry = Notification(
        user_id=user, title=title, body=body, child_id=child,
        target_type=scope, target_id=str(child), scope=scope, event_key=key, data=data,
    )
    repo.emit(cur, entry, f"{scope}_reminder")


def _age_months(date_of_birth, now=None) -> int | None:
    """Tính tuổi theo tháng (floor) từ ngày sinh."""
    today = (now or datetime.now(timezone.utc)).date()
    if date_of_birth is None:
        return None
    dob = date_of_birth if hasattr(date_of_birth, 'year') else date_of_birth
    months = (today.year - dob.year) * 12 + (today.month - dob.month)
    if today.day < dob.day:
        months -= 1
    return max(0, months)


def generate(conn, user, now=None, *, repo=repository, assessment_service=assessment):
    now = now or datetime.now(timezone.utc)
    with conn.cursor() as cur:
        prefs = repo.get_preferences(cur, user) or {}
        local = now + timedelta(minutes=prefs.get('timezone_offset', 420))
        can_emit = (local.hour, local.minute) >= (
            prefs.get('send_hour', 8),
            prefs.get('send_minute', 0),
        )
        day = local.date()
        children = repo.accessible_children(cur, user)
        for child in children:
            for scope in ('assessment', 'growth'):
                target = ScopedNotifications(user, child['id'], scope)
                if not repo.can_edit(cur, target):
                    continue
                if scope == 'assessment':
                    state = assessment_service.overview(conn, child, prefs.get('timezone_offset', 420))
                    age = state['age_months']
                    current_key = f'{user}:{child["id"]}:assessment:{age}:'
                    repo.resolve_assessments(cur, target, current_key, state['latest_completed'] is not None or not state['set'])
                    stage = assessment_stage(state, day)
                    if not can_emit or stage is None:
                        continue
                    if stage == 'repeat':
                        repo.resolve_event(cur, NotificationEvent(current_key + 'open'))
                    emit(cur, child['id'], user, scope, current_key+stage,
                         f'{child["full_name"]} · Đánh giá mốc {age} tháng',
                         f'Bài đánh giá mốc {age} tháng chưa hoàn thành. Bạn có thể bắt đầu hoặc tiếp tục bài đánh giá.',
                         {'age_months': age}, repo=repo)
                else:
                    # --- Growth reminders: per-metric, gộp cùng hạn ---
                    age_months = _age_months(child['date_of_birth'], now)
                    # Ngoài phạm vi theo dõi (>= 61 tháng) → resolve tất cả
                    if age_months is not None and age_months >= 61:
                        repo.resolve_growth(cur, target)
                        continue

                    metric_labels = [
                        ('weight', 'cân nặng'),
                        ('height', 'chiều cao'),
                        ('head_circumference', 'vòng đầu'),
                    ]
                    due_metrics = []  # (metric, label, due_on, stage_int)

                    for metric, label in metric_labels:
                        setting = repo.growth_setting(cur, child['id'], user, metric) or {}

                        interval = effective_interval(metric, age_months or 0, setting)
                        if interval is None:
                            # Tắt hoặc ngoài phạm vi tuổi → resolve
                            repo.resolve_growth_metric(cur, target, metric)
                            continue

                        last = repo.latest_measurement_day(cur, child['id'], metric) or child['date_of_birth']
                        due = growth_due(last, interval, setting)

                        # Invalidate stale notifications
                        repo.resolve_growth_metric(cur, target, metric, current_dates=(last.isoformat(), due.isoformat()))

                        if not can_emit or day < due or day < child['date_of_birth']:
                            continue

                        # FRS §4: stage 0 = đúng hạn, stage 1 = nhắc lại sau 3 ngày
                        overdue_days = (day - due).days
                        stage = 1 if overdue_days >= 3 else 0
                        if stage == 1:
                            # Resolve stage 0 khi đã chuyển sang stage 1
                            repo.resolve_event(cur, NotificationEvent(f'{user}:{child["id"]}:{metric}:{due}:0'))
                        due_metrics.append((metric, label, due, stage))

                    # --- Gộp các chỉ số cùng due_on + stage thành 1 notification ---
                    # Nhóm theo (due_on, stage)
                    groups: dict = {}
                    for metric, label, due, stage in due_metrics:
                        key = (due, stage)
                        groups.setdefault(key, []).append((metric, label))

                    for (due, stage), items in groups.items():
                        if len(items) == 1:
                            metric, label = items[0]
                            event_key = f'{user}:{child["id"]}:{metric}:{due}:{stage}'
                            title = f'{child["full_name"]} · Cập nhật {label}'
                            body = f'Đến lịch ghi số đo {label} của bé. Cập nhật khi bạn có số đo mới.'
                            data = {
                                'metric': metric,
                                'metrics': [metric],
                                'due_on': due.isoformat(),
                                'last_measured_on': None,
                            }
                        else:
                            # Nhiều chỉ số cùng hạn → gộp
                            metrics = [m for m, _ in items]
                            labels = [lb for _, lb in items]
                            # event_key: dùng tất cả metric sort để idempotent
                            key_metrics = '_'.join(sorted(metrics))
                            event_key = f'{user}:{child["id"]}:multi:{key_metrics}:{due}:{stage}'
                            joined = ', '.join(labels[:-1]) + ' và ' + labels[-1] if len(labels) > 1 else labels[0]
                            title = f'{child["full_name"]} · Cập nhật {joined}'
                            body = f'Đến lịch ghi số đo {joined} của bé. Cập nhật khi bạn có số đo mới.'
                            data = {
                                'metric': metrics[0],  # primary metric để deep link
                                'metrics': metrics,
                                'due_on': due.isoformat(),
                            }
                        emit(cur, child['id'], user, 'growth', event_key, title, body, data, repo=repo)


def inbox(conn, user, offset=0, limit=50, *, repo=repository):
    with conn.cursor() as cur:
        count = repo.unread_count(cur, user)
        rows = repo.inbox_items(cur, user, offset, limit + 1)
    return {"items": rows[:limit], "has_more": len(rows) > limit, "unread_count": count}


def mark_read(conn, user_id, ids, all_items, *, repo=repository):
    target = NotificationReadSelection(user_id, tuple(ids), all_items)
    with conn, conn.cursor() as cur:
        repo.mark_read(cur, target)


def preferences(conn, user_id, *, repo=repository):
    with conn.cursor() as cur:
        return repo.get_preferences(cur, user_id)


def save_preferences(conn, user_id, values, *, repo=repository):
    entry = NotificationPreferences(user_id, **values)
    with conn, conn.cursor() as cur:
        repo.upsert_preferences(cur, entry)


def growth_settings(conn, child_id, user_id, *, repo=repository):
    with conn.cursor() as cur:
        age_months = _age_months(repo.child_birth_date(cur, child_id)) or 0
        settings = {row["metric"]: row for row in repo.growth_settings_for_child(cur, child_id, user_id)}
        result = {}
        for metric in ("weight", "height", "head_circumference"):
            setting = settings.get(metric, {})
            result[metric] = {
                "enabled": setting.get("enabled", True),
                "mode": setting.get("mode", "age_based"),
                "interval_days": setting.get("interval_days"),
                "snoozed_until": setting.get("snoozed_until"),
                "age_based_interval": age_based_interval(metric, age_months),
            }
    return {"age_months": age_months, "metrics": result}


def save_growth_settings(conn, child_id, user_id, settings, *, repo=repository):
    with conn, conn.cursor() as cur:
        for metric, values in settings.items():
            entry = GrowthReminderSetting(child_id, user_id, metric, **values)
            repo.upsert_growth_setting(cur, entry, changed=values.keys())


def register_device(conn, user_id, session_id, token, platform, *, repo=repository):
    entry = DeviceToken(user_id, token, platform, session_id)
    with conn, conn.cursor() as cur:
        repo.register_device(cur, entry)


def remove_device(conn, user_id, token, *, repo=repository):
    target = DeviceTokenForUser(user_id, token)
    with conn, conn.cursor() as cur:
        repo.remove_device(cur, target)
