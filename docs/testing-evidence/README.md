# Bằng chứng kiểm thử hệ thống (V1 & V2)

Thư mục này lưu bằng chứng kiểm thử tự động của lượt chạy nền V1 và lượt chạy hồi quy V2. Kết quả hai lượt chạy và các ca chạy bổ sung được trình bày trong [ALL_TEST_RESULTS.md](ALL_TEST_RESULTS.md).

## Cấu trúc thư mục

- Thông số môi trường, phần cứng, phiên bản công cụ và cách cô lập dữ liệu kiểm thử. [environment.md](environment.md)
- Bằng chứng lượt chạy nền trong [`v1/`](v1/). [Backend Auth](v1/backend_auth.xml), [Backend Non-Auth](v1/backend_non_auth.xml), [AI Service](v1/ai-service.xml), [Mobile](v1/mobile_summary.txt), [phân tích tĩnh Mobile](v1/mobile_analyze.txt), [Admin Web](v1/admin-web.txt).
- Bằng chứng lượt chạy hồi quy và các ca chạy bổ sung trong [`v2/`](v2/).
  - Backend có 408 ca Auth đạt, 433 ca Non-Auth đạt trong lượt chạy mặc định, 1 ca MinIO đạt và 8 ca migration đạt khi chạy bổ sung. [Auth](v2/backend_auth_v2.xml), [Non-Auth](v2/backend_non_auth_v2.xml), [MinIO](v2/backend_minio_v2.xml), [migration compaction](v2/backend_skip8_check.txt), [chuỗi migration](v2/backend_skip_chain_check.txt).
  - AI Service có 131 ca đạt. [Kết quả AI Service](v2/ai-service-v2.xml)
  - Mobile có 805 ca đạt và 4 ca bỏ qua trong lượt chạy mặc định. Phân tích tĩnh ghi nhận 0 vấn đề. [Lượt chạy mặc định](v2/mobile_v2_summary.txt), [phân tích tĩnh](v2/mobile_analyze_v2.txt), [kiểm thử tăng trưởng bổ sung](v2/mobile_growth_live_v2.txt), [kiểm thử mọc răng bổ sung](v2/mobile_teething_skip_check.txt).
  - Admin Web có 58 ca đạt. [Kết quả Admin Web](v2/admin-web-v2.txt)
