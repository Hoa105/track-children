# Môi trường kiểm thử và phiên bản mã nguồn (EX01)

- **Run ID:** `20261209-45408065`
- **Thời điểm thu thập:** `2026-12-09 00:16 +07:00`
- **Git Commit (HEAD):** `454080659d825c3d4ef1757f603c0adcd1f17f66` (`45408065` — `refactor(assessment,growth): reorganize configs and format assessment endpoints`)
- **Trạng thái Working Tree:** Có thay đổi chưa commit (`M .gitignore`, `README.md`, `docker-compose.yml`, `*/Dockerfile`, `*/README.md`, `scripts/*-mobile*.ps1`, `docs/DEPLOYMENT_GUIDE.md`) và các file mới chưa track (`docs/SYSTEM_*`, `docker-compose.local.yml`, `docker-compose.live.yml`, `.env.*.example`, `track.ps1`, `admin-web/nginx.conf`). Các file mã nguồn nghiệp vụ và bộ test tự động ở `backend/`, `ai-service/`, `mobile/test/`, `admin-web/tests/` nguyên vẹn theo commit `45408065`.

## 1. Phần cứng & Hệ điều hành máy chạy kiểm thử hiện tại

- **Hệ điều hành:** Microsoft Windows NT `10.0.26300.0` (`X64`)
- **CPU:** `11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz` (`8` luồng logic)
- **RAM:** `7.7 GB` khả dụng (`8 GB` vật lý)
- **Ghi chú tách biệt môi trường huấn luyện lịch sử:** Mô hình ST-GCN (`kdst_v1`) được huấn luyện trước đó trên CPU trong ~3 giờ, 35 epoch theo `ai-service/training/RESULTS.md`; không suy diễn phần cứng huấn luyện lịch sử từ máy chạy test hiện tại.

## 2. Công cụ, Runtime & Tạo phẩm theo thành phần

| Thành phần | Công cụ / Runtime | Phiên bản xác minh thực tế | Ghi chú cô lập kiểm thử |
|---|---|---|---|
| **Backend** | Python `.venv` + `pytest` + PostgreSQL + R | Python `3.12.10`, `pytest 8.4.2`, `fastapi 0.142.2`, `psycopg 3.3.6`, PostgreSQL `16.16` (`pgvector/pgvector:pg16`), R `4.6.1` | Dùng container Docker PostgreSQL test riêng (`*_test`), không đụng DB ứng dụng (`track-children-local-db-1`) |
| **AI Service** | Docker `track-children-local-ai-service` (`python:3.12-slim`) | `pytest 8.4.2`, `cv2 5.1.0`, `onnxruntime 1.32.0`, `mediapipe 1.2.3`, model `kdst_v1.onnx` | `.venv` trên Windows không cài `cv2`/`mediapipe`; chạy `pytest` trong container `track-children-local-ai-service` cô lập, mock LLM |
| **Mobile App** | Flutter / Dart SDK | Flutter `3.47.5` (`stable`, rev `6a19cca564`), Dart `3.13.4`, DevTools `2.60.0` | `flutter test --no-pub --machine`; APK release `tech.trackchildren.app` v`1.0.0` (`minSdk 24`) |
| **Admin Web** | Node.js / npm / `jsdom` | Node `v25.8.2`, npm `11.11.1`, React `^18.3.1`, Vite `^6.0.0`, `jsdom ^29.1.1` | `node --test tests/*.test.js` chạy trên `jsdom` với mock `fetch` |
| **Container Runtime** | Docker Engine | Docker `29.10.1` (build `c48360f`) | Stack `track-children-local-*` đang chạy tách biệt; kiểm thử DB dùng container test riêng |

## 3. Thiết bị thật & Trình duyệt

- **Thiết bị Android thật / iOS / Trình duyệt Admin Web thật:** Chưa kết nối trực tiếp trong phiên chạy tự động này (nhóm đồ án bổ sung thông số thiết bị thực tế và trình duyệt khi thực hiện EX04).
