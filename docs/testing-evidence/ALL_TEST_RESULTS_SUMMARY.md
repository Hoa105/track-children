# TỔNG HỢP TOÀN BỘ KẾT QUẢ KIỂM THỬ HỆ THỐNG BÉ LỚN KHÔN (`track-children`)

- **Commit nền:** `454080659d825c3d4ef1757f603c0adcd1f17f66` (`45408065`)
- **Ngày hoàn tất:** `2026-12-09`
- **Báo cáo chi tiết:** [SYSTEM_TESTING_EXECUTION_REPORT.md](../SYSTEM_TESTING_EXECUTION_REPORT.md) (V1) · [SYSTEM_TESTING_EXECUTION_REPORT_V2.md](../SYSTEM_TESTING_EXECUTION_REPORT_V2.md) (V2)
- **Môi trường & cô lập dữ liệu:** [environment.md](environment.md)

---

## 1. Bảng tổng hợp kết quả V1 → V2 (không cộng trùng)

> **Quy tắc tính:** Tỷ lệ đạt tính trên **tổng số test case** (bao gồm Fail, Setup Error và Skip), **không cộng trùng** các lượt chạy lại. Tổng số test tăng từ **1.812** (V1) lên **1.848** (V2) do bổ sung **36** test case mới thuộc nhóm **INT01–INT06**.

| Thành phần | Tổng (V1) | Đạt (V1) | Fail / Error / Skip (V1) | Tổng (V2) | Đạt (V2) | Fail (V2) | Setup Error (V2) | Skip (V2) | Tỷ lệ đạt (V2) |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| **Backend** | 823 | 787 | 4 Fail, 31 Error, 1 Skip | **850** | **850** | **0** | **0** | **0** | **100.00%** |
| **AI Service** | 126 | 126 | 0 Fail, 0 Skip | **131** | **131** | **0** | **0** | **0** | **100.00%** |
| **Mobile App** | 809 | 739 | 68 Fail, 2 Skip | **809** | **807** | **0** | **0** | **2** | **99.75%** |
| **Admin Web** | 54 | 54 | 0 Fail, 0 Skip | **58** | **58** | **0** | **0** | **0** | **100.00%** |
| **Tổng cộng** | **1812** | **1706** | **72 Fail, 31 Error, 3 Skip** | **1848** | **1846** | **0** | **0** | **2** | **99.89%** |

- Phân tích tĩnh Mobile (`dart analyze`): **0 issues** ([mobile_analyze_v2.txt](v2/mobile_analyze_v2.txt)).

---

## 2. Chi tiết kết quả theo từng lượt thực thi V2

### 2.1. Backend (`850/850 Pass` — `100.00%`)
1. **Nhóm Auth (`tests/auth`):** **408 Pass, 0 Fail, 0 Error, 0 Skip** — [backend_auth_v2.xml](v2/backend_auth_v2.xml)
   - Đã khắc phục **BE01** (`test_migrate_runner.py` 4/4 Pass với container test cô lập + `SET LOCAL app.auth_025_approved`/`026_approved` trong `test_registration.py`).
2. **Nhóm Non-Auth (chạy mặc định):** **433 Pass, 0 Fail, 0 Error, 8 Skip** — [backend_non_auth_v2.xml](v2/backend_non_auth_v2.xml)
   - Đã khắc phục **BE02** (`tests/growth/conftest.py`, `test_live_http.py`), **BE03** (30 setup errors ở `test_assessment_admin.py`, `test_assessment_mobile.py`, `test_assessment_live_http.py`).
   - Đã bổ sung **INT01** (`test_sharing_all_scopes.py`: 6/6 Pass), **INT02** (`test_assessment_mobile.py`: +4 case, 16/16 Pass), **INT05** (`test_growth_who_reference.py`: 17/17 Pass).
3. **Nhóm MinIO Storage (`tests/test_storage_minio.py` — BE04):** **1 Pass, 0 Fail, 0 Skip** — [backend_minio_v2.xml](v2/backend_minio_v2.xml)
4. **Nhóm 8 test Migration Compaction chạy bổ sung (khi bật cờ phê duyệt `025`/`026`):** **8/8 Pass**
   - `tests/test_auth_compaction_025.py` (5/5 Pass) + `tests/test_auth_compaction_026.py` (1/1 Pass) — [backend_skip8_check.txt](v2/backend_skip8_check.txt)
   - `tests/test_auth_migration_chain.py` (2/2 Pass) — [backend_skip_chain_check.txt](v2/backend_skip_chain_check.txt)

### 2.2. AI Service (`131/131 Pass` — `100.00%`)
- **Toàn bộ `ai-service/tests`:** **131 Pass, 0 Fail, 0 Skip** — [ai-service-v2.xml](v2/ai-service-v2.xml)
  - Đã bổ sung **INT03 & INT04**: `test_pg_stores.py` (2/2 Pass trên PostgreSQL `ex02_ai_test`) và `test_reviews.py` (+3 case biên `59/60/61`, 3/3 Pass).
- **Thực nghiệm mô hình ST-GCN (`kdst_v1`, kế thừa từ V1, không huấn luyện lại):**
  - Tập dữ liệu: 399 trẻ; tập test cố định: 60 trẻ / 3.051 mẫu; kích thước ONNX: `2.077.344` bytes (~2.08 MB).
  - `accuracy = 0.7043592264831203` (~70.4%), `macro_f1 = 0.5715654382104349` (~0.572), `item_recognition_accuracy = 0.8367748279252704` (~83.7%), `min_confidence = 0.7` (Selective Accuracy ~81.5%, Coverage ~59.9%).

### 2.3. Mobile App (`807/809 Pass, 2 Skip` — `99.75%`)
1. **Chạy mặc định toàn bộ `mobile/test`:** **805 Pass, 0 Fail, 4 Skip** — [mobile_v2_summary.txt](v2/mobile_v2_summary.txt)
   - Đã khắc phục toàn bộ **68 Fail** ở V1 (**MB01**: 51 case tăng trưởng, **MB02**: 6 case hồ sơ trẻ, **MB03**: 11 case hoạt động/đồng bộ/thông báo/tiêm chủng/photobooth/mọc răng).
2. **Chạy bổ sung 2 Live HTTP smoke test (MB04):** **2/2 Pass**
   - `auth_live_test.dart`: **1/1 Pass** (qua `backend/tests/auth/live_server.py` cổng `8009`, DB `ex02_auth_live_test`).
   - `growth_live_test.dart`: **1/1 Pass** (sau khi cập nhật API hiện tại và sửa `GrowthApi.login()` gửi kèm `device`) — [mobile_growth_live_v2.txt](v2/mobile_growth_live_v2.txt).
3. **2 case còn Skip (`teething_knowledge_test.dart`, `teething_reference_test.dart`):**
   - Chạy trực tiếp 2 file đạt **25 Pass, 2 Skip, 0 Fail** — [mobile_teething_skip_check.txt](v2/mobile_teething_skip_check.txt).
   - 2 case Skip do thiếu tệp `docs/update-teeth/01_DU_LIEU_2_TAB.json` (không có trong workspace lẫn lịch sử Git).

### 2.4. Admin Web (`58/58 Pass` — `100.00%`)
- **Toàn bộ `admin-web/tests/*.test.js`:** **58 Pass, 0 Fail, 0 Skip** — [admin-web-v2.txt](v2/admin-web-v2.txt)
  - Đã bổ sung **INT06**: `activities.test.js` (2/2 Pass) và `vaccination.test.js` (2/2 Pass).
