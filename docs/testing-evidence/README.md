# Bằng chứng kiểm thử hệ thống (V1 & V2)

Thư mục này tổng hợp các bằng chứng kiểm thử tự động đã lọc gọn (loại bỏ thư mục tạm `pytest-tmp-*`, file log rỗng và JSONL thô) phục vụ đối chiếu cho hai báo cáo:
- **[ALL_TEST_RESULTS_SUMMARY.md](ALL_TEST_RESULTS_SUMMARY.md): Tệp tổng hợp tất cả kết quả test V1 → V2 vào một nơi**
- [SYSTEM_TESTING_EXECUTION_REPORT.md](../SYSTEM_TESTING_EXECUTION_REPORT.md) (V1 — trước sửa lỗi)
- [SYSTEM_TESTING_EXECUTION_REPORT_V2.md](../SYSTEM_TESTING_EXECUTION_REPORT_V2.md) (V2 — sau sửa lỗi, hồi quy và chạy bổ sung các case Skip)

## Cấu trúc thư mục

- [environment.md](environment.md): Thông số môi trường, phần cứng, phiên bản công cụ và cơ chế cô lập dữ liệu test.
- `v1/`: Bằng chứng lượt chạy nền V1 (`ai-service.xml`, `backend_auth.xml`, `backend_non_auth.xml`, `admin-web.txt`, `mobile_summary.txt`, `mobile_analyze.txt`).
- `v2/`: Bằng chứng lượt chạy hồi quy V2 và các case Skip chạy bổ sung:
  - Backend: `backend_auth_v2.xml` (408/408), `backend_non_auth_v2.xml` (433/441, 8 Skip mặc định), `backend_minio_v2.xml` (1/1), `backend_skip8_check.txt` + `backend_skip_chain_check.txt` (8/8 Pass).
  - AI Service: `ai-service-v2.xml` (131/131).
  - Mobile App: `mobile_v2_summary.txt` (805 Pass, 0 Fail, 4 Skip mặc định), `mobile_analyze_v2.txt` (0 issues), `mobile_growth_live_v2.txt` (1/1 Pass), `mobile_teething_skip_check.txt` (25 Pass, 2 Skip).
  - Admin Web: `admin-web-v2.txt` (58/58).
