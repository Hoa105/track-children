# Track Children

Hệ màu giao diện mobile: [APP_COLORS.md](docs/APP_COLORS.md).
Hướng dẫn triển khai hệ thống (Domain, Server, 24/24): [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md).

Ứng dụng hỗ trợ phụ huynh và người chăm sóc theo dõi sức khỏe, sự phát triển
và các hoạt động hằng ngày của trẻ.

## Lệnh nhanh

Mở PowerShell ở thư mục gốc. Chạy `.\track.ps1` để xem danh sách lệnh.

| Việc cần làm | Lệnh |
| --- | --- |
| Thiết lập lần đầu | `.\track.ps1 setup` |
| Chạy local | `.\track.ps1 start` |
| Xem trạng thái | `.\track.ps1 status` |
| Xem log Backend | `.\track.ps1 logs backend` |
| Dừng local | `.\track.ps1 stop` |
| Chạy live qua Cloudflare | `.\track.ps1 start -Live` |
| Kiểm tra live | `.\track.ps1 status -Live` |
| Build và cài APK release | `.\track.ps1 apk -Release` |

### Lần đầu chạy local

Cần Docker Desktop với Docker Compose **2.24.4 trở lên** và Python 3. Để build APK,
cài thêm Flutter, Android SDK và ADB.

```powershell
.\track.ps1 setup
.\track.ps1 migrate -ApproveAuthCompaction
.\track.ps1 start
```

Lệnh `setup` tạo `.env.local` và sinh secret cho local. Lệnh `migrate` chuẩn bị cả hai
cơ sở dữ liệu. Tham số phê duyệt chỉ cần khi migration Auth 025/026 còn chờ.

- API kiểm tra tại `http://127.0.0.1:18000/health`.
- Admin Web mở tại `http://127.0.0.1:15173`.
- `.\track.ps1 apk` dùng API local và chuyển tiếp cổng API, MinIO qua USB.
- `.\track.ps1 apk -Release` dùng API live. Thêm `-NoInstall` nếu chỉ cần file APK
  hoặc `-DeviceId <id>` nếu đang kết nối nhiều thiết bị.

Môi trường live cần thiết lập lần đầu theo [hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md).
Local dùng project Docker `track-children-local` và các volume riêng. Live dùng
project Docker `track-children` hiện có. Trên macOS/Linux, sau khi chuẩn bị
database chung và đặt `TRACK_SHARED_AI_DATABASE_URL` trong `.env.local`, chạy
`docker compose -p track-children-local --env-file .env.local -f docker-compose.yml -f docker-compose.local.yml up -d`.
Xem [cấu hình database AI cũ](docs/database/SHARED_AI_DATABASE.md#quay-lui) khi cần rollback.

## Kiến trúc hệ thống

Track Children là một monorepo gồm ứng dụng Flutter, Admin Web, Backend và AI Service. Cấu hình Compose mặc định dùng PostgreSQL chung cho Backend và AI Service.

| Thành phần | Công nghệ | Trách nhiệm |
| --- | --- | --- |
| `mobile/` | Flutter, Dart | Giao diện cho phụ huynh và người chăm sóc. Các màn hình gọi API qua lớp client hoặc repository của tính năng. `DemoStore` dùng `ChangeNotifier` cho trạng thái dùng chung, còn `AuthService` quản lý phiên đăng nhập. |
| `admin-web/` | React, Vite | Giao diện quản trị. Mã theo tính năng nằm trong `src/features/`, còn `src/core/api.js` là lớp gọi API dùng chung. Nginx chuyển tiếp `/api/backend` đến Backend trong Docker. Vite phục vụ phát triển trực tiếp. |
| `backend/` | FastAPI, PostgreSQL | API mobile và quản trị. Xử lý xác thực, quyền chia sẻ hồ sơ, đánh giá phát triển, hoạt động, nhật ký, tăng trưởng, tiêm chủng, mọc răng và thông báo. |
| `ai-service/` | FastAPI, PostgreSQL, MediaPipe, ONNX Runtime | Phân tích video nhật ký và tạo đánh giá tổng hợp. `InsightWorker` xử lý video từ hàng đợi PostgreSQL. Tùy cấu hình, luồng xử lý dùng trích xuất tư thế, mô hình K-DST và Gemini hoặc Claude. |

### Luồng giao tiếp và dữ liệu

- **Mobile và Admin Web** gọi Backend qua HTTP. Khi triển khai theo [hướng dẫn Cloudflare Tunnel](docs/DEPLOYMENT_GUIDE.md), các tên miền công khai chuyển tiếp đến Backend, Admin Web và MinIO trên máy chủ.
- **Backend** lưu dữ liệu nghiệp vụ trong PostgreSQL (`db`). MinIO lưu ảnh và video đính kèm nhật ký. Backend cấp URL ký sẵn để ứng dụng truy cập tệp.
- **Backend → AI Service** qua HTTP nội bộ bằng client `app/shared/clients/ai_service.py`. Với video, AI Service ghi công việc vào schema `ai_vision` trong PostgreSQL và trả mã công việc. Mobile hỏi trạng thái qua Backend để lấy kết quả khi worker hoàn tất.
- **Docker Compose** khởi chạy các dịch vụ cùng PostgreSQL và MinIO. Có thể bật thêm `notification-worker` và `auth-worker` qua các profile `notifications` và `auth-v2`.

### Các tầng Backend

| Tầng | Trách nhiệm |
| --- | --- |
| Router (`router.py`) | Tiếp nhận request FastAPI, khai báo đầu vào, gắn các dependency xác thực và chuyển yêu cầu sang phần xử lý. |
| Service | Kiểm tra điều kiện nghiệp vụ, điều phối Repository hoặc dịch vụ ngoài, đóng gói dữ liệu ghi và chuẩn bị kết quả. Ví dụ Growth dùng thêm `tracking.py` và `evaluation.py`. |
| Repository (`repository.py` và các module repository chuyên biệt) | Thực thi truy vấn SQL và ánh xạ giá trị đưa vào câu lệnh. Backend dùng kết nối `psycopg2` qua pool và `psycopg` 3 cho các luồng dùng `transaction()`. |
| Thực thể (`entities.py`) | Biểu diễn dữ liệu lưu trữ theo bảng và khóa chính. Một số thao tác cập nhật hoặc xóa theo nhóm dùng đối tượng điều kiện có kiểu. Các model request và response được khai báo theo từng tính năng. |

### Cấu trúc thư mục chính

```text
track-children/
├── mobile/
│   ├── lib/
│   │   ├── main.dart
│   │   ├── config/          # Cấu hình ứng dụng
│   │   ├── features/        # Màn hình và logic theo tính năng
│   │   ├── models/          # Kiểu dữ liệu phía ứng dụng
│   │   ├── platform/        # Tích hợp nền tảng
│   │   └── services/        # API client, phiên đăng nhập và trạng thái dùng chung
│   ├── assets/
│   └── test/
├── backend/
│   ├── app/
│   │   ├── main.py          # Điểm khởi chạy FastAPI
│   │   ├── core/            # Cấu hình, bảo mật và kết nối cơ sở dữ liệu
│   │   ├── features/        # Router, Service, Repository và thực thể theo tính năng
│   │   ├── shared/          # Kiểm tra quyền, client tích hợp và ghi nhật ký dùng chung
│   │   └── seed/            # Tạo dữ liệu mẫu
│   ├── data/                # Cấu hình và dữ liệu Auth, Assessment, Growth
│   ├── migrations/
│   └── tests/
├── ai-service/
│   ├── app/
│   │   ├── main.py          # Gắn router và khởi động worker theo cấu hình
│   │   ├── insights/        # API, worker và lưu kết quả phân tích video
│   │   ├── reviews/         # API và lưu đánh giá tổng hợp
│   │   ├── video/           # Kiểm tra, giải mã và lấy khung hình
│   │   ├── pose/            # Trích xuất đặc trưng tư thế
│   │   ├── kdst/            # Chấm kết quả theo mô hình K-DST
│   │   └── llm/             # Tích hợp Gemini và Claude
│   ├── migrations/
│   ├── models/
│   └── tests/
├── admin-web/
│   ├── src/
│   │   ├── app/             # Điều hướng và bố cục chính
│   │   ├── core/            # API và hạ tầng dùng chung
│   │   ├── features/        # Các màn hình quản trị theo tính năng
│   │   └── shared/          # Thành phần giao diện dùng chung
│   └── vite.config.js
├── docs/                    # Tài liệu API, cơ sở dữ liệu và triển khai
├── scripts/                 # Lệnh hỗ trợ phát triển và build
├── docker-compose.yml      # Cấu hình dùng chung
├── docker-compose.local.yml
├── docker-compose.live.yml
└── track.ps1               # Lệnh vận hành trên Windows
```

## Phát triển từng thành phần

- [Flutter Mobile](mobile/README.md)
- [FastAPI Backend](backend/README.md)
- [AI Service](ai-service/README.md)
- [Admin Web](admin-web/README.md)
- [Triển khai live, migration và khôi phục](docs/DEPLOYMENT_GUIDE.md)
