-- =====================================================================
-- 040 – Định nghĩa hàm seed dữ liệu demo đầy đủ (idempotent, opt-in):
--   - 3 tài khoản phụ huynh (account.users + notification.preferences)
--   - 5 hồ sơ trẻ ở các độ tuổi khác nhau (4, 8, 12, 24, 36 tháng)
--   - Chia sẻ hồ sơ (child_members, child_member_permissions, child_invitations, ownership_transfers)
--   - Tăng trưởng (measurements, evaluations, reminder_settings)
--   - Tiêm chủng (child_vaccinations, child_vaccine_plans) & Mọc răng (child_teeth)
--   - Hoạt động (child_activity_progress, activity_favorites)
--   - Nhật ký (diary_entries, diary_entry_domains, diary_media)
--   - Đánh giá phát triển (assessments, assessment_questions, assessment_answers, assessment_results)
--   - Thông báo (notification.notifications)
--
-- Bảo mật Live:
--   - Migration chỉ tạo hàm account.seed_demo_data(password_hashes text[]), KHÔNG tự động thực thi
--     khi chạy migrate để tránh tạo tài khoản / mật khẩu mặc định trên Live.
--   - Dùng python -m scripts.seed_demo trên database demo riêng để cấp mật khẩu lúc chạy.
-- =====================================================================

CREATE OR REPLACE FUNCTION account.seed_demo_data(password_hashes text[]) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF current_database() !~ '_demo(_test)?$' THEN
        RAISE EXCEPTION 'Demo seed requires a dedicated _demo or _demo_test database';
    END IF;
    IF cardinality(password_hashes) IS DISTINCT FROM 3 OR
        EXISTS (SELECT FROM unnest(password_hashes) AS hash WHERE hash IS NULL OR hash NOT LIKE '$argon2id$%') OR
        (SELECT count(DISTINCT hash) FROM unnest(password_hashes) AS hash) <> 3 THEN
        RAISE EXCEPTION 'Demo seed requires three distinct Argon2id password hashes';
    END IF;
    -- -----------------------------------------------------------------
    -- 1. 3 Phụ huynh (account.users) & cài đặt thông báo
    -- -----------------------------------------------------------------
    INSERT INTO account.users (
        id, email, phone, password_hash, display_name, gender, date_of_birth,
        default_relationship, status, email_verified_at, phone_verified_at, consented_at
    ) VALUES
    (
        '10000000-0000-4000-8000-000000000001',
        'parent1@example.com',
        NULL,
        password_hashes[1],
        'Ph? huynh demo 1',
        'female',
        DATE '1990-01-01',
        'mother',
        'active',
        now(),
        NULL,
        now()
    ),
    (
        '10000000-0000-4000-8000-000000000002',
        'parent2@example.com',
        NULL,
        password_hashes[2],
        'Ph? huynh demo 2',
        'male',
        DATE '1990-01-02',
        'father',
        'active',
        now(),
        NULL,
        now()
    ),
    (
        '10000000-0000-4000-8000-000000000003',
        'parent3@example.com',
        NULL,
        password_hashes[3],
        'Ph? huynh demo 3',
        'female',
        DATE '1990-01-03',
        'mother',
        'active',
        now(),
        NULL,
        now()
    )
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO notification.preferences (
        user_id, push_enabled, timezone_offset, send_hour, send_minute, growth_interval_days
    ) VALUES
        ('10000000-0000-4000-8000-000000000001', true, 420, 8,  0, 30),
        ('10000000-0000-4000-8000-000000000002', true, 420, 8, 30, 30),
        ('10000000-0000-4000-8000-000000000003', true, 420, 9,  0, 15)
    ON CONFLICT (user_id) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 2. 5 Hồ sơ trẻ (child.children)
    -- -----------------------------------------------------------------
    INSERT INTO child.children (
        id, owner_user_id, full_name, nickname, date_of_birth, gender,
        gestational_weeks, birth_weight_kg, birth_height_cm, note
    ) VALUES
    (
        '10000000-0000-4000-8000-000000000101',
        '10000000-0000-4000-8000-000000000001',
        'B? demo 1',
        'Demo 1',
        (CURRENT_DATE - INTERVAL '4 months')::date,
        'male',
        39, 3.25, 50.0,
        'Bé bú mẹ hoàn toàn, ngủ ngoan.'
    ),
    (
        '10000000-0000-4000-8000-000000000102',
        '10000000-0000-4000-8000-000000000001',
        'B? demo 2',
        'Demo 2',
        (CURRENT_DATE - INTERVAL '12 months')::date,
        'female',
        40, 3.10, 49.5,
        'Bé đang tập đi và bắt đầu nói các từ đơn.'
    ),
    (
        '10000000-0000-4000-8000-000000000103',
        '10000000-0000-4000-8000-000000000002',
        'B? demo 3',
        'Demo 3',
        (CURRENT_DATE - INTERVAL '24 months')::date,
        'male',
        38, 3.40, 51.0,
        'Bé hiếu động, thích chơi xếp hình.'
    ),
    (
        '10000000-0000-4000-8000-000000000104',
        '10000000-0000-4000-8000-000000000003',
        'B? demo 4',
        'Demo 4',
        (CURRENT_DATE - INTERVAL '8 months')::date,
        'female',
        37, 2.85, 48.0,
        'Bé đang tập ngồi vững và ăn dặm 2 bữa/ngày.'
    ),
    (
        '10000000-0000-4000-8000-000000000105',
        '10000000-0000-4000-8000-000000000003',
        'B? demo 5',
        'Demo 5',
        (CURRENT_DATE - INTERVAL '36 months')::date,
        'male',
        40, 3.50, 51.5,
        'Bé đi học mẫu giáo, thích vẽ và kể chuyện.'
    )
    ON CONFLICT (id) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 3. Chia sẻ hồ sơ (members, permissions, invitations, ownership_transfers)
    -- -----------------------------------------------------------------
    INSERT INTO child.child_members (id, child_id, user_id, relationship, status) VALUES
        ('10000000-0000-4000-8000-000000000201', '10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000002', 'father', 'active'),
        ('10000000-0000-4000-8000-000000000202', '10000000-0000-4000-8000-000000000102', '10000000-0000-4000-8000-000000000002', 'father', 'active'),
        ('10000000-0000-4000-8000-000000000203', '10000000-0000-4000-8000-000000000103', '10000000-0000-4000-8000-000000000001', 'mother', 'active'),
        ('10000000-0000-4000-8000-000000000204', '10000000-0000-4000-8000-000000000104', '10000000-0000-4000-8000-000000000001', 'other_guardian', 'active')
    ON CONFLICT (child_id, user_id) DO NOTHING;

    INSERT INTO child.child_member_permissions (member_id, data_scope, access_level)
    SELECT '10000000-0000-4000-8000-000000000201', s, 'edit'
    FROM unnest(ARRAY['growth','assessment','vaccination','teething','diary','activities']) AS s
    ON CONFLICT (member_id, data_scope) DO NOTHING;

    INSERT INTO child.child_member_permissions (member_id, data_scope, access_level) VALUES
        ('10000000-0000-4000-8000-000000000202', 'growth',      'edit'),
        ('10000000-0000-4000-8000-000000000202', 'assessment',  'view'),
        ('10000000-0000-4000-8000-000000000202', 'vaccination', 'edit'),
        ('10000000-0000-4000-8000-000000000202', 'teething',    'edit'),
        ('10000000-0000-4000-8000-000000000202', 'diary',       'edit'),
        ('10000000-0000-4000-8000-000000000202', 'activities',  'edit')
    ON CONFLICT (member_id, data_scope) DO NOTHING;

    INSERT INTO child.child_member_permissions (member_id, data_scope, access_level)
    SELECT '10000000-0000-4000-8000-000000000203', s, 'edit'
    FROM unnest(ARRAY['growth','assessment','vaccination','teething','diary','activities']) AS s
    ON CONFLICT (member_id, data_scope) DO NOTHING;

    INSERT INTO child.child_member_permissions (member_id, data_scope, access_level) VALUES
        ('10000000-0000-4000-8000-000000000204', 'growth',      'view'),
        ('10000000-0000-4000-8000-000000000204', 'assessment',  'none'),
        ('10000000-0000-4000-8000-000000000204', 'vaccination', 'view'),
        ('10000000-0000-4000-8000-000000000204', 'teething',    'view'),
        ('10000000-0000-4000-8000-000000000204', 'diary',       'view'),
        ('10000000-0000-4000-8000-000000000204', 'activities',  'none')
    ON CONFLICT (member_id, data_scope) DO NOTHING;

    INSERT INTO child.child_invitations (
        id, child_id, inviter_id, invitee_email, invitee_user_id, invite_code,
        relationship, proposed_permissions, status, expires_at, responded_at
    ) VALUES
    (
        '10000000-0000-4000-8000-000000000251',
        '10000000-0000-4000-8000-000000000101',
        '10000000-0000-4000-8000-000000000001',
        'parent2@example.com',
        '10000000-0000-4000-8000-000000000002',
        'SEED01ACC1',
        'father',
        '{"growth":"edit","assessment":"edit","vaccination":"edit","teething":"edit","diary":"edit","activities":"edit"}'::jsonb,
        'accepted',
        now() + INTERVAL '7 days',
        now() - INTERVAL '10 days'
    ),
    (
        '10000000-0000-4000-8000-000000000252',
        '10000000-0000-4000-8000-000000000105',
        '10000000-0000-4000-8000-000000000003',
        'parent2@example.com',
        '10000000-0000-4000-8000-000000000002',
        'SEED05INV1',
        'other_guardian',
        '{"growth":"view","vaccination":"view","teething":"view","diary":"view"}'::jsonb,
        'pending',
        now() + INTERVAL '7 days',
        NULL
    )
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO child.ownership_transfers (
        id, child_id, from_user_id, to_user_id, status, expires_at
    ) VALUES (
        '10000000-0000-4000-8000-000000000281',
        '10000000-0000-4000-8000-000000000102',
        '10000000-0000-4000-8000-000000000001',
        '10000000-0000-4000-8000-000000000002',
        'pending',
        now() + INTERVAL '7 days'
    )
    ON CONFLICT DO NOTHING;

    -- -----------------------------------------------------------------
    -- 4. Tăng trưởng (growth.measurements, growth.evaluations, reminder_settings)
    -- -----------------------------------------------------------------
    INSERT INTO growth.measurements (
        id, child_id, metric, value, measure_position, measured_on, measured_at, note, created_by
    ) VALUES
    ('10000000-0000-4000-8000-000000000301', '10000000-0000-4000-8000-000000000101', 'weight', 5.80, NULL,    CURRENT_DATE - 30, ((CURRENT_DATE - 30)::timestamp + TIME '09:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Cân tháng thứ 3', '10000000-0000-4000-8000-000000000001'),
    ('10000000-0000-4000-8000-000000000302', '10000000-0000-4000-8000-000000000101', 'height', 61.5, 'lying', CURRENT_DATE - 30, ((CURRENT_DATE - 30)::timestamp + TIME '09:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Đo nằm tháng thứ 3', '10000000-0000-4000-8000-000000000001'),
    ('10000000-0000-4000-8000-000000000303', '10000000-0000-4000-8000-000000000101', 'weight', 6.80, NULL,    CURRENT_DATE - 2,  ((CURRENT_DATE - 2)::timestamp  + TIME '09:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Cân tháng thứ 4', '10000000-0000-4000-8000-000000000002'),
    ('10000000-0000-4000-8000-000000000304', '10000000-0000-4000-8000-000000000101', 'height', 64.0, 'lying', CURRENT_DATE - 2,  ((CURRENT_DATE - 2)::timestamp  + TIME '09:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Đo nằm tháng thứ 4', '10000000-0000-4000-8000-000000000002'),
    ('10000000-0000-4000-8000-000000000305', '10000000-0000-4000-8000-000000000101', 'head_circumference', 41.5, NULL, CURRENT_DATE - 2, ((CURRENT_DATE - 2)::timestamp + TIME '09:10:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Vòng đầu tháng 4', '10000000-0000-4000-8000-000000000001'),

    ('10000000-0000-4000-8000-000000000311', '10000000-0000-4000-8000-000000000102', 'weight', 8.50, NULL,    CURRENT_DATE - 60, ((CURRENT_DATE - 60)::timestamp + TIME '10:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Cân tháng thứ 10', '10000000-0000-4000-8000-000000000001'),
    ('10000000-0000-4000-8000-000000000312', '10000000-0000-4000-8000-000000000102', 'height', 72.0, 'lying', CURRENT_DATE - 60, ((CURRENT_DATE - 60)::timestamp + TIME '10:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Đo nằm tháng thứ 10', '10000000-0000-4000-8000-000000000001'),
    ('10000000-0000-4000-8000-000000000313', '10000000-0000-4000-8000-000000000102', 'weight', 9.20, NULL,    CURRENT_DATE - 3,  ((CURRENT_DATE - 3)::timestamp  + TIME '08:30:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Cân tròn 1 tuổi', '10000000-0000-4000-8000-000000000001'),
    ('10000000-0000-4000-8000-000000000314', '10000000-0000-4000-8000-000000000102', 'height', 74.5, 'lying', CURRENT_DATE - 3,  ((CURRENT_DATE - 3)::timestamp  + TIME '08:35:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Đo nằm tròn 1 tuổi', '10000000-0000-4000-8000-000000000001'),

    ('10000000-0000-4000-8000-000000000321', '10000000-0000-4000-8000-000000000103', 'weight', 11.40, NULL,       CURRENT_DATE - 90, ((CURRENT_DATE - 90)::timestamp + TIME '09:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', '21 tháng', '10000000-0000-4000-8000-000000000002'),
    ('10000000-0000-4000-8000-000000000322', '10000000-0000-4000-8000-000000000103', 'height', 85.0,  'standing', CURRENT_DATE - 90, ((CURRENT_DATE - 90)::timestamp + TIME '09:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', '21 tháng', '10000000-0000-4000-8000-000000000002'),
    ('10000000-0000-4000-8000-000000000323', '10000000-0000-4000-8000-000000000103', 'weight', 12.30, NULL,       CURRENT_DATE - 5,  ((CURRENT_DATE - 5)::timestamp  + TIME '09:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Tròn 2 tuổi', '10000000-0000-4000-8000-000000000002'),
    ('10000000-0000-4000-8000-000000000324', '10000000-0000-4000-8000-000000000103', 'height', 87.8,  'standing', CURRENT_DATE - 5,  ((CURRENT_DATE - 5)::timestamp  + TIME '09:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Tròn 2 tuổi', '10000000-0000-4000-8000-000000000002'),

    ('10000000-0000-4000-8000-000000000331', '10000000-0000-4000-8000-000000000104', 'weight', 7.90, NULL,    CURRENT_DATE - 4, ((CURRENT_DATE - 4)::timestamp + TIME '10:00:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', '8 tháng tuổi', '10000000-0000-4000-8000-000000000003'),
    ('10000000-0000-4000-8000-000000000332', '10000000-0000-4000-8000-000000000104', 'height', 69.0, 'lying', CURRENT_DATE - 4, ((CURRENT_DATE - 4)::timestamp + TIME '10:05:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', '8 tháng tuổi', '10000000-0000-4000-8000-000000000003'),

    ('10000000-0000-4000-8000-000000000341', '10000000-0000-4000-8000-000000000105', 'weight', 14.40, NULL,       CURRENT_DATE - 6, ((CURRENT_DATE - 6)::timestamp + TIME '08:45:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Khám sức khỏe 3 tuổi', '10000000-0000-4000-8000-000000000003'),
    ('10000000-0000-4000-8000-000000000342', '10000000-0000-4000-8000-000000000105', 'height', 96.2,  'standing', CURRENT_DATE - 6, ((CURRENT_DATE - 6)::timestamp + TIME '08:50:00') AT TIME ZONE 'Asia/Ho_Chi_Minh', 'Khám sức khỏe 3 tuổi', '10000000-0000-4000-8000-000000000003')
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO growth.evaluations (
        id, child_id, measurement_id, paired_measurement_id, indicator, z_score, classification, standard_version
    ) VALUES
        ('10000000-0000-4000-8000-000000000351', '10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000303', NULL, 'wfa',  -0.250, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000352', '10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000304', NULL, 'lhfa',  0.050, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000353', '10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000305', NULL, 'hcfa', -0.100, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000354', '10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000303', '10000000-0000-4000-8000-000000000304', 'wfl', -0.180, 'normal', 'WHO-2006'),

        ('10000000-0000-4000-8000-000000000355', '10000000-0000-4000-8000-000000000102', '10000000-0000-4000-8000-000000000313', NULL, 'wfa',   0.220, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000356', '10000000-0000-4000-8000-000000000102', '10000000-0000-4000-8000-000000000314', NULL, 'lhfa',  0.190, 'normal', 'WHO-2006'),

        ('10000000-0000-4000-8000-000000000357', '10000000-0000-4000-8000-000000000103', '10000000-0000-4000-8000-000000000323', NULL, 'wfa',   0.100, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000358', '10000000-0000-4000-8000-000000000103', '10000000-0000-4000-8000-000000000324', NULL, 'lhfa',  0.210, 'normal', 'WHO-2006'),

        ('10000000-0000-4000-8000-000000000359', '10000000-0000-4000-8000-000000000104', '10000000-0000-4000-8000-000000000331', NULL, 'wfa',   0.000, 'normal', 'WHO-2006'),
        ('10000000-0000-4000-8000-000000000360', '10000000-0000-4000-8000-000000000105', '10000000-0000-4000-8000-000000000341', NULL, 'wfa',   0.080, 'normal', 'WHO-2006')
    ON CONFLICT (measurement_id, indicator) DO NOTHING;

    INSERT INTO growth.reminder_settings (child_id, user_id, metric, enabled, mode, interval_days, appointment_on) VALUES
        ('10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000001', 'weight', true,  'age_based', NULL, CURRENT_DATE + 28),
        ('10000000-0000-4000-8000-000000000101', '10000000-0000-4000-8000-000000000001', 'height', true,  'age_based', NULL, CURRENT_DATE + 28),
        ('10000000-0000-4000-8000-000000000102', '10000000-0000-4000-8000-000000000001', 'weight', true,  'custom',    30,   NULL),
        ('10000000-0000-4000-8000-000000000103', '10000000-0000-4000-8000-000000000002', 'weight', true,  'custom',    60,   NULL),
        ('10000000-0000-4000-8000-000000000104', '10000000-0000-4000-8000-000000000003', 'weight', true,  'custom',    15,   CURRENT_DATE + 10),
        ('10000000-0000-4000-8000-000000000105', '10000000-0000-4000-8000-000000000003', 'height', true,  'custom',    90,   NULL)
    ON CONFLICT (child_id, user_id, metric) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 5. Tiêm chủng (health.child_vaccinations, health.child_vaccine_plans)
    -- -----------------------------------------------------------------
    INSERT INTO health.child_vaccinations (
        child_id, schedule_id, status, vaccinated_at, place, reaction_note, created_by
    )
    SELECT
        v.child_id,
        s.id,
        v.status,
        v.vaccinated_at,
        v.place,
        v.reaction_note,
        v.created_by
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000101'::uuid, 'hepb-0',  'done',    (CURRENT_DATE - INTERVAL '4 months')::date, 'BV Phụ sản Hà Nội', 'Không sốt', '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000101'::uuid, '5in1-1',  'done',    (CURRENT_DATE - INTERVAL '2 months')::date, 'Trạm y tế phường',  'Sốt nhẹ 37.8°C tối hôm tiêm', '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000101'::uuid, '5in1-2',  'done',    (CURRENT_DATE - INTERVAL '1 month')::date,  'Trạm y tế phường',  'Bình thường', '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000101'::uuid, '5in1-3',  'planned', NULL, NULL, NULL, '10000000-0000-4000-8000-000000000001'::uuid),

        ('10000000-0000-4000-8000-000000000102'::uuid, 'hepb-0',  'done',    (CURRENT_DATE - INTERVAL '12 months')::date, 'BV Phụ sản Hà Nội', NULL, '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000102'::uuid, '5in1-1',  'done',    (CURRENT_DATE - INTERVAL '10 months')::date, 'VNVC Cầu Giấy',     NULL, '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000102'::uuid, '5in1-2',  'done',    (CURRENT_DATE - INTERVAL '9 months')::date,  'VNVC Cầu Giấy',     NULL, '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000102'::uuid, '5in1-3',  'done',    (CURRENT_DATE - INTERVAL '8 months')::date,  'VNVC Cầu Giấy',     NULL, '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000102'::uuid, 'imojev-1','planned', NULL, NULL, NULL, '10000000-0000-4000-8000-000000000001'::uuid),

        ('10000000-0000-4000-8000-000000000103'::uuid, 'hepb-0',  'done',    (CURRENT_DATE - INTERVAL '24 months')::date, 'BV Việt Pháp',      NULL, '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, '6in1-1',  'done',    (CURRENT_DATE - INTERVAL '22 months')::date, 'VNVC Đống Đa',      NULL, '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, '6in1-2',  'done',    (CURRENT_DATE - INTERVAL '21 months')::date, 'VNVC Đống Đa',      NULL, '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, '6in1-3',  'done',    (CURRENT_DATE - INTERVAL '20 months')::date, 'VNVC Đống Đa',      NULL, '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, '6in1-4',  'done',    (CURRENT_DATE - INTERVAL '6 months')::date,  'VNVC Đống Đa',      NULL, '10000000-0000-4000-8000-000000000002'::uuid),

        ('10000000-0000-4000-8000-000000000104'::uuid, 'hepb-0',  'done',    (CURRENT_DATE - INTERVAL '8 months')::date,  'BV Từ Dũ',          NULL, '10000000-0000-4000-8000-000000000003'::uuid),
        ('10000000-0000-4000-8000-000000000104'::uuid, '5in1-1',  'done',    (CURRENT_DATE - INTERVAL '6 months')::date,  'Trạm y tế P.5',     NULL, '10000000-0000-4000-8000-000000000003'::uuid),
        ('10000000-0000-4000-8000-000000000104'::uuid, '5in1-2',  'done',    (CURRENT_DATE - INTERVAL '5 months')::date,  'Trạm y tế P.5',     NULL, '10000000-0000-4000-8000-000000000003'::uuid),

        ('10000000-0000-4000-8000-000000000105'::uuid, 'hepb-0',  'done',    (CURRENT_DATE - INTERVAL '36 months')::date, 'BV Từ Dũ',          NULL, '10000000-0000-4000-8000-000000000003'::uuid),
        ('10000000-0000-4000-8000-000000000105'::uuid, 'flu-1',   'done',    (CURRENT_DATE - INTERVAL '12 months')::date, 'VNVC Quận 1',       NULL, '10000000-0000-4000-8000-000000000003'::uuid),
        ('10000000-0000-4000-8000-000000000105'::uuid, 'flu-2',   'skipped', NULL, NULL, 'Bé bị cảm nhẹ nên hoãn đợt này', '10000000-0000-4000-8000-000000000003'::uuid)
    ) AS v(child_id, sched_code, status, vaccinated_at, place, reaction_note, created_by)
    JOIN health.vaccine_schedules s ON s.code = v.sched_code
    ON CONFLICT (child_id, schedule_id, occurrence) DO NOTHING;

    INSERT INTO health.child_vaccine_plans (child_id, vaccine_id, included, updated_by)
    SELECT p.child_id, vac.id, p.included, p.updated_by
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000103'::uuid, '6in1', true,  '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, '5in1', false, '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000105'::uuid, 'flu',  true,  '10000000-0000-4000-8000-000000000003'::uuid)
    ) AS p(child_id, vcode, included, updated_by)
    JOIN health.vaccines vac ON vac.code = p.vcode
    ON CONFLICT (child_id, vaccine_id) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 6. Mọc răng sữa (health.child_teeth)
    -- -----------------------------------------------------------------
    INSERT INTO health.child_teeth (child_id, tooth_code, erupted_at, note, created_by) VALUES
        ('10000000-0000-4000-8000-000000000104', '71', (CURRENT_DATE - INTERVAL '6 weeks')::date, 'Nhú răng đầu tiên', '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000104', '81', (CURRENT_DATE - INTERVAL '4 weeks')::date, 'Bé hơi chảy dãi',   '10000000-0000-4000-8000-000000000003'),

        ('10000000-0000-4000-8000-000000000102', '71', (CURRENT_DATE - INTERVAL '5 months')::date, NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000102', '81', (CURRENT_DATE - INTERVAL '5 months')::date, NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000102', '51', (CURRENT_DATE - INTERVAL '3 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000102', '61', (CURRENT_DATE - INTERVAL '3 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000102', '52', (CURRENT_DATE - INTERVAL '1 month')::date,  NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000102', '62', (CURRENT_DATE - INTERVAL '1 month')::date,  NULL, '10000000-0000-4000-8000-000000000001'),

        ('10000000-0000-4000-8000-000000000103', '71', (CURRENT_DATE - INTERVAL '17 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000103', '81', (CURRENT_DATE - INTERVAL '17 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000103', '51', (CURRENT_DATE - INTERVAL '15 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000103', '61', (CURRENT_DATE - INTERVAL '15 months')::date, NULL, '10000000-0000-4000-8000-000000000002'),
        ('10000000-0000-4000-8000-000000000103', '54', (CURRENT_DATE - INTERVAL '9 months')::date,  NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000103', '64', (CURRENT_DATE - INTERVAL '9 months')::date,  NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000103', '74', (CURRENT_DATE - INTERVAL '8 months')::date,  NULL, '10000000-0000-4000-8000-000000000001'),
        ('10000000-0000-4000-8000-000000000103', '84', (CURRENT_DATE - INTERVAL '8 months')::date,  NULL, '10000000-0000-4000-8000-000000000001'),

        ('10000000-0000-4000-8000-000000000105', '51', (CURRENT_DATE - INTERVAL '27 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '61', (CURRENT_DATE - INTERVAL '27 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '71', (CURRENT_DATE - INTERVAL '29 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '81', (CURRENT_DATE - INTERVAL '29 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '53', (CURRENT_DATE - INTERVAL '18 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '63', (CURRENT_DATE - INTERVAL '18 months')::date, NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '55', (CURRENT_DATE - INTERVAL '6 months')::date,  NULL, '10000000-0000-4000-8000-000000000003'),
        ('10000000-0000-4000-8000-000000000105', '65', (CURRENT_DATE - INTERVAL '6 months')::date,  NULL, '10000000-0000-4000-8000-000000000003')
    ON CONFLICT (child_id, tooth_code) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 7. Hoạt động (activity.activity_favorites & activity.child_activity_progress)
    -- -----------------------------------------------------------------
    INSERT INTO activity.activity_favorites (user_id, activity_id, is_favorite)
    SELECT u.user_id, a.id, true
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000001'::uuid, 0),
        ('10000000-0000-4000-8000-000000000001'::uuid, 1),
        ('10000000-0000-4000-8000-000000000002'::uuid, 2),
        ('10000000-0000-4000-8000-000000000003'::uuid, 3),
        ('10000000-0000-4000-8000-000000000003'::uuid, 4)
    ) AS u(user_id, ord)
    JOIN LATERAL (
        SELECT id FROM activity.activities WHERE status = 'published' ORDER BY id LIMIT 1 OFFSET u.ord
    ) a ON true
    ON CONFLICT (user_id, activity_id) DO NOTHING;

    INSERT INTO activity.child_activity_progress (child_id, activity_id, status, completed_at, updated_by)
    SELECT p.child_id, a.id, p.status, p.completed_at, p.updated_by
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000101'::uuid, 0, 'done',        now() - INTERVAL '3 days', '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000101'::uuid, 1, 'in_progress', NULL,                      '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000102'::uuid, 2, 'done',        now() - INTERVAL '5 days', '10000000-0000-4000-8000-000000000001'::uuid),
        ('10000000-0000-4000-8000-000000000103'::uuid, 3, 'done',        now() - INTERVAL '2 days', '10000000-0000-4000-8000-000000000002'::uuid),
        ('10000000-0000-4000-8000-000000000104'::uuid, 4, 'done',        now() - INTERVAL '4 days', '10000000-0000-4000-8000-000000000003'::uuid),
        ('10000000-0000-4000-8000-000000000105'::uuid, 5, 'done',        now() - INTERVAL '1 day',  '10000000-0000-4000-8000-000000000003'::uuid)
    ) AS p(child_id, ord, status, completed_at, updated_by)
    JOIN LATERAL (
        SELECT id FROM activity.activities WHERE status = 'published' ORDER BY id LIMIT 1 OFFSET p.ord
    ) a ON true
    ON CONFLICT (child_id, activity_id) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 8. Nhật ký phát triển (diary.diary_entries, diary_entry_domains, diary_media)
    -- -----------------------------------------------------------------
    INSERT INTO diary.diary_entries (
        id, child_id, author_id, title, content, entry_date, entry_at, mood
    ) VALUES
    (
        '10000000-0000-4000-8000-000000000501',
        '10000000-0000-4000-8000-000000000101',
        '10000000-0000-4000-8000-000000000001',
        'Bắp biết lẫy lần đầu',
        'Sáng nay Bắp tự lật từ ngửa sang sấp trên thảm và ngóc đầu nhìn mẹ cười.',
        CURRENT_DATE - 5,
        (CURRENT_DATE - 5)::timestamp + TIME '09:30:00',
        'happy'
    ),
    (
        '10000000-0000-4000-8000-000000000502',
        '10000000-0000-4000-8000-000000000102',
        '10000000-0000-4000-8000-000000000002',
        'Sóc tự đứng vững 5 giây',
        'Bố quay lại khoảnh khắc Sóc tự buông tay khỏi ghế và đứng vững.',
        CURRENT_DATE - 3,
        (CURRENT_DATE - 3)::timestamp + TIME '17:15:00',
        'excited'
    ),
    (
        '10000000-0000-4000-8000-000000000503',
        '10000000-0000-4000-8000-000000000103',
        '10000000-0000-4000-8000-000000000001',
        'Gấu ghép được tháp 6 khối gỗ',
        'Bé tập trung xếp từng khối gỗ và biết gọi tên màu xanh, đỏ.',
        CURRENT_DATE - 2,
        (CURRENT_DATE - 2)::timestamp + TIME '15:00:00',
        'happy'
    ),
    (
        '10000000-0000-4000-8000-000000000504',
        '10000000-0000-4000-8000-000000000104',
        '10000000-0000-4000-8000-000000000003',
        'Mây vỗ tay theo nhạc',
        'Khi nghe bài hát quen thuộc, Mây tự vỗ tay và bập bẹ theo nhịp.',
        CURRENT_DATE - 4,
        (CURRENT_DATE - 4)::timestamp + TIME '10:20:00',
        'happy'
    ),
    (
        '10000000-0000-4000-8000-000000000505',
        '10000000-0000-4000-8000-000000000105',
        '10000000-0000-4000-8000-000000000003',
        'Tôm kể chuyện ở lớp mẫu giáo',
        'Hôm nay Tôm kể lại đầy đủ câu chuyện cô giáo đọc ở trường cho mẹ nghe.',
        CURRENT_DATE - 1,
        (CURRENT_DATE - 1)::timestamp + TIME '19:45:00',
        'proud'
    )
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO diary.diary_entry_domains (entry_id, domain_id)
    SELECT m.entry_id, d.id
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000501'::uuid, 'gross_motor'),
        ('10000000-0000-4000-8000-000000000502'::uuid, 'gross_motor'),
        ('10000000-0000-4000-8000-000000000503'::uuid, 'fine_motor'),
        ('10000000-0000-4000-8000-000000000503'::uuid, 'cognitive'),
        ('10000000-0000-4000-8000-000000000504'::uuid, 'language'),
        ('10000000-0000-4000-8000-000000000505'::uuid, 'language'),
        ('10000000-0000-4000-8000-000000000505'::uuid, 'social_emotional')
    ) AS m(entry_id, domain_code)
    JOIN criteria.developmental_domains d ON d.code = m.domain_code
    ON CONFLICT (entry_id, domain_id) DO NOTHING;

    INSERT INTO diary.diary_media (id, entry_id, media_type, url, sort_order, status) VALUES
        ('10000000-0000-4000-8000-000000000551', '10000000-0000-4000-8000-000000000501', 'image', '/static/diary/seed-bap-lat.jpg', 0, 'ready'),
        ('10000000-0000-4000-8000-000000000552', '10000000-0000-4000-8000-000000000502', 'image', '/static/diary/seed-soc-dung.jpg', 0, 'ready'),
        ('10000000-0000-4000-8000-000000000553', '10000000-0000-4000-8000-000000000503', 'image', '/static/diary/seed-gau-xep-hinh.jpg', 0, 'ready')
    ON CONFLICT (id) DO NOTHING;

    UPDATE diary.diary_entries
    SET media_order = ARRAY['10000000-0000-4000-8000-000000000551'::uuid]
    WHERE id = '10000000-0000-4000-8000-000000000501' AND media_order = '{}';

    UPDATE diary.diary_entries
    SET media_order = ARRAY['10000000-0000-4000-8000-000000000552'::uuid]
    WHERE id = '10000000-0000-4000-8000-000000000502' AND media_order = '{}';

    UPDATE diary.diary_entries
    SET media_order = ARRAY['10000000-0000-4000-8000-000000000553'::uuid]
    WHERE id = '10000000-0000-4000-8000-000000000503' AND media_order = '{}';

    -- -----------------------------------------------------------------
    -- 9. Đánh giá phát triển (assessment.assessments, questions, answers, results)
    -- -----------------------------------------------------------------
    INSERT INTO assessment.assessments (
        id, child_id, caregiver_id, question_set_id, age_basis, birth_date_used,
        regression_response, caregiver_concern, caregiver_note, status, started_at, completed_at
    )
    SELECT
        a.id, a.child_id, a.caregiver_id, qs.id, 'chronological', c.date_of_birth,
        'no', 'no', a.caregiver_note, a.status, a.started_at, a.completed_at
    FROM (VALUES
        ('10000000-0000-4000-8000-000000000601'::uuid, '10000000-0000-4000-8000-000000000101'::uuid, '10000000-0000-4000-8000-000000000001'::uuid, 'cdc-04m-v1', 'Bé phản xạ tốt với âm thanh và ánh sáng.', 'completed',   now() - INTERVAL '7 days', now() - INTERVAL '7 days' + INTERVAL '10 minutes'),
        ('10000000-0000-4000-8000-000000000602'::uuid, '10000000-0000-4000-8000-000000000102'::uuid, '10000000-0000-4000-8000-000000000001'::uuid, 'cdc-12m-v1', 'Bé phát triển đúng mốc 12 tháng.',          'completed',   now() - INTERVAL '4 days', now() - INTERVAL '4 days' + INTERVAL '12 minutes'),
        ('10000000-0000-4000-8000-000000000603'::uuid, '10000000-0000-4000-8000-000000000103'::uuid, '10000000-0000-4000-8000-000000000002'::uuid, 'cdc-24m-v1', 'Đang đánh giá mốc 24 tháng cho bé.',        'in_progress', now() - INTERVAL '1 day',  NULL),
        ('10000000-0000-4000-8000-000000000604'::uuid, '10000000-0000-4000-8000-000000000104'::uuid, '10000000-0000-4000-8000-000000000003'::uuid, 'cdc-06m-v1', 'Bé đạt hầu hết các mốc 6 tháng.',          'completed',   now() - INTERVAL '6 days', now() - INTERVAL '6 days' + INTERVAL '8 minutes'),
        ('10000000-0000-4000-8000-000000000605'::uuid, '10000000-0000-4000-8000-000000000105'::uuid, '10000000-0000-4000-8000-000000000003'::uuid, 'cdc-36m-v1', 'Bé giao tiếp tốt với bạn bè.',             'completed',   now() - INTERVAL '2 days', now() - INTERVAL '2 days' + INTERVAL '15 minutes')
    ) AS a(id, child_id, caregiver_id, set_code, caregiver_note, status, started_at, completed_at)
    JOIN child.children c ON c.id = a.child_id
    JOIN assessment.question_sets qs ON qs.code = a.set_code
    ON CONFLICT (id) DO NOTHING;

    INSERT INTO assessment.assessment_questions (assessment_id, content_item_id, revision, order_index)
    SELECT
        asm.id,
        ci.id,
        rev.revision,
        ROW_NUMBER() OVER (PARTITION BY asm.id ORDER BY ci.order_index, ci.id) - 1
    FROM assessment.assessments asm
    JOIN assessment.content_items ci
        ON ci.question_set_id = asm.question_set_id
       AND ci.kind = 'skill'
       AND ci.deleted_at IS NULL
    JOIN LATERAL (
        SELECT cr.revision
        FROM assessment.content_revisions cr
        WHERE cr.content_item_id = ci.id
        ORDER BY cr.revision DESC
        LIMIT 1
    ) rev ON true
    WHERE asm.id IN (
        '10000000-0000-4000-8000-000000000601',
        '10000000-0000-4000-8000-000000000602',
        '10000000-0000-4000-8000-000000000603',
        '10000000-0000-4000-8000-000000000604',
        '10000000-0000-4000-8000-000000000605'
    )
    ON CONFLICT (assessment_id, content_item_id) DO NOTHING;

    INSERT INTO assessment.assessment_answers (assessment_id, content_item_id, answer, note)
    SELECT
        aq.assessment_id,
        aq.content_item_id,
        CASE WHEN aq.order_index = 0 THEN 'achieved'
             WHEN aq.order_index % 5 = 4 THEN 'not_yet'
             ELSE 'achieved' END,
        NULL
    FROM assessment.assessment_questions aq
    JOIN assessment.assessments asm ON asm.id = aq.assessment_id
    WHERE asm.id IN (
        '10000000-0000-4000-8000-000000000601',
        '10000000-0000-4000-8000-000000000602',
        '10000000-0000-4000-8000-000000000604',
        '10000000-0000-4000-8000-000000000605'
    )
       OR (asm.id = '10000000-0000-4000-8000-000000000603' AND aq.order_index < 2)
    ON CONFLICT (assessment_id, content_item_id) DO NOTHING;

    INSERT INTO assessment.assessment_results (
        assessment_id, rules_version, question_set_version,
        skill_content_versions, engine_snapshot, view_snapshot, snapshot_schema_version
    )
    SELECT
        asm.id,
        'cdc-rules-v1',
        qs.version,
        '{}'::jsonb,
        '{"overall_status":"on_track","seed":true}'::jsonb,
        '{"summary":"Trẻ phát triển phù hợp với độ tuổi, tiếp tục duy trì các hoạt động tương tác hằng ngày."}'::jsonb,
        '1.0'
    FROM assessment.assessments asm
    JOIN assessment.question_sets qs ON qs.id = asm.question_set_id
    WHERE asm.id IN (
        '10000000-0000-4000-8000-000000000601',
        '10000000-0000-4000-8000-000000000602',
        '10000000-0000-4000-8000-000000000604',
        '10000000-0000-4000-8000-000000000605'
    )
    ON CONFLICT (assessment_id) DO NOTHING;

    -- -----------------------------------------------------------------
    -- 10. Thông báo (notification.notifications)
    -- -----------------------------------------------------------------
    INSERT INTO notification.notifications (
        id, user_id, type_id, child_id, scope, title, body, target_type, target_id, event_key, read_at
    )
    SELECT
        n.id,
        n.user_id,
        nt.id,
        n.child_id,
        n.scope,
        n.title,
        n.body,
        n.target_type,
        n.target_id,
        n.event_key,
        n.read_at
    FROM (VALUES
        (
            '10000000-0000-4000-8000-000000000701'::uuid,
            '10000000-0000-4000-8000-000000000001'::uuid,
            'growth_reminder',
            '10000000-0000-4000-8000-000000000101'::uuid,
            'growth',
            'Nhắc cập nhật cân nặng & chiều cao cho Bắp',
            'Đã đến lịch đo tăng trưởng định kỳ tháng này cho bé Trần Gia Bảo.',
            'growth',
            '10000000-0000-4000-8000-000000000101',
            'seed:notif:0701',
            NULL::timestamptz
        ),
        (
            '10000000-0000-4000-8000-000000000702'::uuid,
            '10000000-0000-4000-8000-000000000002'::uuid,
            'assessment_reminder',
            '10000000-0000-4000-8000-000000000103'::uuid,
            'assessment',
            'Hoàn tất bài đánh giá 24 tháng cho Gấu',
            'Bạn đang làm dở bài đánh giá phát triển mốc 24 tháng của bé Trần Minh Khôi.',
            'assessment',
            '10000000-0000-4000-8000-000000000603',
            'seed:notif:0702',
            NULL::timestamptz
        ),
        (
            '10000000-0000-4000-8000-000000000703'::uuid,
            '10000000-0000-4000-8000-000000000002'::uuid,
            'growth_reminder',
            '10000000-0000-4000-8000-000000000105'::uuid,
            'sharing',
            'Lời mời chia sẻ hồ sơ bé Lê Hoàng Nam',
            'Ph? huynh demo 3 đã gửi lời mời chia sẻ hồ sơ bé Tôm cho bạn.',
            'invitation',
            '10000000-0000-4000-8000-000000000252',
            'seed:notif:0703',
            NULL::timestamptz
        ),
        (
            '10000000-0000-4000-8000-000000000704'::uuid,
            '10000000-0000-4000-8000-000000000003'::uuid,
            'assessment_reminder',
            '10000000-0000-4000-8000-000000000104'::uuid,
            'assessment',
            'Đã hoàn thành đánh giá cho bé Mây',
            'Kết quả đánh giá phát triển của bé Lê Ngọc Hân đã được lưu.',
            'assessment',
            '10000000-0000-4000-8000-000000000604',
            'seed:notif:0704',
            now() - INTERVAL '2 days'
        )
    ) AS n(id, user_id, type_code, child_id, scope, title, body, target_type, target_id, event_key, read_at)
    LEFT JOIN notification.notification_types nt ON nt.code = n.type_code
    ON CONFLICT (id) DO NOTHING;
END;
$$;

REVOKE ALL ON FUNCTION account.seed_demo_data(text[]) FROM PUBLIC;
