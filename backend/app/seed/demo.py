"""Tài khoản + hồ sơ trẻ demo, khớp DemoStore của mobile (mobile/lib/services/api_config.dart).

Chỉ dùng khi phát triển (DEV_AUTH=true), để mobile đồng bộ sổ tiêm lên backend
trước khi có đăng nhập thật. Chạy lại an toàn:

    python -m app.seed.demo
"""

import datetime as dt
from decimal import Decimal
from uuid import UUID

import psycopg2

from app.core.config import settings
from app.features.auth import repository as accounts
from app.features.auth.entities import AccountUser
from app.features.children import repository as profiles
from app.features.children.entities import ChildProfile

# Mật khẩu demo của mobile (TreXanh123) — hash bcrypt chỉ để thỏa NOT NULL, chưa dùng để đăng nhập
_PASSWORD_HASH = "$2b$12$demo.only.not.a.real.hash.for.login.xxxxxxxxxxxxxxxxxx"

PARENTS = [
    ("00000000-0000-4000-8000-000000000001", "demo@trackchildren.vn", "Nguyễn Thị Hoa", "hoa_nguyen", "mẹ"),
    ("00000000-0000-4000-8000-000000000002", "bo@trackchildren.vn", "Trần Minh Đức", "duc_tran", "bố"),
]

RELATIONSHIP_CODES = {"mẹ": "mother", "bố": "father"}

# (id, chủ, tên, giới tính, số tháng tuổi) — DemoStore._fixture
CHILDREN = [
    ("00000000-0000-4000-8000-000000000101", PARENTS[0][0], "Bảo An", "male", 8),
    ("00000000-0000-4000-8000-000000000102", PARENTS[0][0], "Gia Linh", "female", 30),
    ("00000000-0000-4000-8000-000000000103", PARENTS[1][0], "Minh Khang", "male", 14),
]


def _months_ago(today: dt.date, months: int) -> dt.date:
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    month += 1
    last_day = (dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(year, month, min(today.day, last_day))


def seed(today: dt.date | None = None) -> None:
    today = today or dt.date.today()
    with psycopg2.connect(settings.database_url) as conn, conn.cursor() as cur:
        for user_id, email, name, _, relationship in PARENTS:
            accounts.insert_sample_user(cur, AccountUser(
                id=UUID(user_id), email=email, password_hash=_PASSWORD_HASH, display_name=name,
                default_relationship=RELATIONSHIP_CODES[relationship], status="active",
            ))
        for child_id, owner, name, gender, months in CHILDREN:
            profiles.insert_sample_profile(cur, ChildProfile(
                UUID(child_id), UUID(owner), name, _months_ago(today, months), gender,
                gestational_weeks=40, birth_weight_kg=Decimal("3.2"),
            ))
    print(f"Seeded {len(PARENTS)} parents and {len(CHILDREN)} children.")


if __name__ == "__main__":
    seed()
