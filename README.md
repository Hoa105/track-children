<h1 align="center">
  <img src="mobile/android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png" alt="" width="100" height="100">
  Bé Lớn Khôn
</h1>

**Bé Lớn Khôn** là ứng dụng dành cho phụ huynh và người chăm sóc trẻ nhỏ. Ứng dụng tập trung lịch tiêm, số đo tăng trưởng và nhật ký hằng ngày vào một hồ sơ để gia đình dễ theo dõi sự phát triển của bé theo thời gian.

## Tính năng chính

- **Theo dõi sức khỏe** với biểu đồ tăng trưởng, lịch tiêm chủng và nhật ký mọc răng.
- **Đồng hành cùng bé** với bài đánh giá phát triển và gợi ý hoạt động theo độ tuổi.
- **Lưu nhật ký** bằng ghi chú, ảnh và video. Phụ huynh có thể gửi video hoạt động để AI nhận xét và gợi ý hoạt động tiếp theo.
- **Cùng chăm sóc bé** bằng cách chia sẻ hồ sơ theo quyền truy cập và nhận nhắc lịch trong ứng dụng.

## Lệnh nhanh

Trên Windows, cần Docker Desktop với Docker Compose 2.24.4 trở lên và Python 3. Mở PowerShell ở thư mục gốc và chạy các lệnh sau khi thiết lập môi trường local lần đầu.

```powershell
.\track.ps1 setup
.\track.ps1 migrate -ApproveAuthCompaction
.\track.ps1 start
```

Sau khi khởi động, mở [Admin Web](http://127.0.0.1:15173) hoặc kiểm tra [trạng thái API](http://127.0.0.1:18000/health).

| Việc cần làm | Lệnh |
| --- | --- |
| Xem trạng thái local | `.\track.ps1 status` |
| Xem log Backend | `.\track.ps1 logs backend` |
| Dừng môi trường local | `.\track.ps1 stop` |
| Build và cài APK local | `.\track.ps1 apk` |
| Build và cài APK release | `.\track.ps1 apk -Release` |

Build APK cần Flutter, Android SDK và ADB. Xem [hướng dẫn triển khai](docs/DEPLOYMENT_GUIDE.md) để cấu hình môi trường live và tuyến upload video trực tiếp.

## Thành phần hệ thống

| Thành phần | Công nghệ | Vai trò |
| --- | --- | --- |
| [Ứng dụng di động](mobile/README.md) | Flutter, Dart | Giao diện cho phụ huynh và người chăm sóc |
| [Admin Web](admin-web/README.md) | React, Vite | Giao diện quản trị |
| [Backend](backend/README.md) | FastAPI, PostgreSQL, MinIO | API, xác thực, hồ sơ và lưu trữ tệp nhật ký |
| [AI Service](ai-service/README.md) | FastAPI, MediaPipe, ONNX Runtime | Xử lý video theo hàng đợi và tạo nhận xét |

Xem thêm [kiến trúc](docs/architecture/README.md), [tài liệu API](docs/api/README.md) và [bảng màu giao diện](docs/APP_COLORS.md).
