# Triển khai Track Children trên Windows

Các lệnh hằng ngày nằm trong [README gốc](../README.md#lệnh-nhanh). Hướng dẫn này dành cho lần thiết lập đầu tiên, cập nhật và khôi phục môi trường live.

## 1. Chuẩn bị cấu hình

Cài Docker Desktop với Docker Compose 2.24.4 trở lên, Python 3 và Cloudflare Tunnel. Từ thư mục gốc chạy:

```powershell
.\track.ps1 setup -Live
```

Lệnh tạo `.env.live` từ `.env` cũ nếu có. Với máy mới, lệnh dùng `.env.live.example`. Chạy lại sẽ giữ file đã có. Môi trường local dùng `.env.local`, được tạo bằng `.\track.ps1 setup`. Các file `.env.local` và `.env.live` được Git bỏ qua. Các mẫu `.env.example` trong thư mục Backend và AI vẫn cung cấp giá trị mặc định và cấu hình khi chạy từng dịch vụ trực tiếp. Script ưu tiên file môi trường đã chọn cho các biến Compose nội suy.

| Cấu hình live | Việc cần kiểm tra |
| --- | --- |
| Auth | `AUTH_SECRET` tối thiểu 32 ký tự. Khi bật Auth v2, đặt `AUTH_OTP_SECRET` riêng, cấu hình nhà cung cấp OTP email và tệp văn bản pháp lý đã được duyệt. Docker đặt `APP_ENV=production`. |
| Lưu trữ | Điền thông tin xác thực đang dùng cho hai PostgreSQL và MinIO. Các biến `TRACK_DB_PASSWORD` và `TRACK_AI_DB_PASSWORD` dùng ký tự an toàn trong URI. |
| AI | `AI_SERVICE_TOKEN` được truyền cho cả Backend và AI Service. Chọn `LLM_PROVIDER` và điền khóa của Gemini hoặc Claude nếu muốn chạy phân tích. |
| Tên miền | Đối chiếu `TRACK_API_URL`, `TRACK_ADMIN_URL` và `MINIO_PUBLIC_URL` với hostname trong Cloudflare. Giữ các URL ở dạng HTTPS origin. |
| Worker thông báo | Đặt `TRACK_NOTIFICATIONS=true` và trỏ `FIREBASE_SERVICE_ACCOUNT_FILE` đến file service account trên máy chủ. Auth worker được bật cùng Auth v2. |

Project live giữ tên Docker Compose `track-children` để dùng lại volume hiện có. Kiểm tra tên project trên máy chủ trước lần chuyển đầu tiên. Project local là `track-children-local`, có volume và cổng riêng. Nếu đổi mật khẩu PostgreSQL đã khởi tạo, phải đổi mật khẩu của role trong database và cấu hình ứng dụng đồng bộ. Việc sửa `.env.live` chỉ thay giá trị Compose nhận được.

## 2. Cloudflare Tunnel

Cài `cloudflared` cho tài khoản Windows nếu máy chưa có:

```powershell
winget install --id Cloudflare.cloudflared --exact --source winget --scope user
```

Mở lại PowerShell sau khi cài. Dùng tunnel hiện có của dự án cùng thông tin xác thực tương ứng. File mặc định là `%USERPROFILE%\.cloudflared\config.yml`. Nếu dùng đường dẫn khác, đặt `TRACK_TUNNEL_CONFIG` trong `.env.live`. `TRACK_TUNNEL_NAME` mặc định là `trackchildren-tunnel`.

| Hostname | Origin trên máy Windows |
| --- | --- |
| `api.trackchildren.tech` | `http://127.0.0.1:8000` |
| `admin.trackchildren.tech` | `http://127.0.0.1:5173` |
| `media.trackchildren.tech` | `http://127.0.0.1:9000` |

Khi dùng file ingress dạng YAML của tunnel do máy chủ quản lý, đặt các route trên và kết thúc bằng `service: http_status:404`. Việc tạo tunnel, chuyển tệp xác thực và gắn DNS thực hiện một lần theo [tài liệu Cloudflare](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/).

`start -Live` dùng connector đang phục vụ API nếu có, hoặc khởi động Windows Service `cloudflared` đã cài. Nếu máy chưa cài service, script chạy connector nền với log dưới `.runtime/track/`. Với máy chủ chạy 24/7, cấu hình [Windows Service](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/as-a-service/windows/) và Docker Desktop tự khởi động theo hệ thống. `stop -Live` dừng container và connector do script tự mở. Windows Service được quản lý riêng.

## 3. Khởi chạy và cập nhật

```powershell
.\track.ps1 status -Live
.\track.ps1 deploy -Live
```

Dùng `deploy -Live` cho lần chuyển sang cấu hình chuẩn hoặc khi cập nhật mã. Lệnh dựng image, cập nhật container và kiểm tra các URL công khai. Dùng `start -Live` để chạy lại image có sẵn. Nếu thiếu migration, lệnh sẽ hiển thị danh sách trước khi cập nhật các dịch vụ ứng dụng.

Trên Ubuntu, sau khi khôi phục PostgreSQL và MinIO, dùng `docker-compose.yml`
và `docker-compose.live.yml` theo thứ tự đó. Đặt
`TRACK_SHARED_AI_DATABASE_URL` trong `.env.live` với tài khoản
`track_children_ai_app` trên database `track_children`. Ví dụ khi bật cả hai worker:

```bash
docker compose -p track-children --env-file .env.live \
  -f docker-compose.yml -f docker-compose.live.yml \
  --profile auth-v2 --profile notifications up -d --wait
```

### Gửi video trực tiếp tới Linode qua HTTPS

Tạo bản ghi A `api-direct.trackchildren.tech` trỏ tới IP Linode với chế độ **DNS only**. Cho phép TCP `80` và `443` trong tường lửa của Linode để Caddy cấp và gia hạn chứng chỉ công khai. Profile `direct-video-upload` chỉ công khai `POST /children/{id}/diary/video-insights` và xác thực phiên trước khi chuyển video vào Backend. [HTTPS tự động của Caddy](https://caddyserver.com/docs/automatic-https)

Từ thư mục mã nguồn trên Linode, dùng tệp môi trường của project live đang chạy.

```bash
sudo docker compose -p track-children --env-file .env.live \
  -f docker-compose.yml -f docker-compose.live.yml \
  --profile direct-video-upload up -d --no-deps direct-video-upload
```

Kiểm tra HTTPS trên hostname mới trước khi cài APK. GET `/` phải trả `404`, còn POST upload thiếu phiên phải trả `401`. Chạy một lượt gửi bằng hồ sơ kiểm thử để xác nhận `202` và kiểm tra kết quả hiển thị lại trong Nhật ký.

```powershell
.\track.ps1 apk -Release
```

Bản release dùng API chính `https://api.trackchildren.tech` mặc định gửi video tới `https://api-direct.trackchildren.tech`. Thêm `-NoInstall` để chỉ build APK. Dùng `-VideoUploadBaseUrl` để chỉ định tuyến upload cho một môi trường khác. Để dừng Caddy, dùng cùng lệnh Compose và thay `up -d --no-deps direct-video-upload` bằng `stop direct-video-upload`.

### Migration cơ sở dữ liệu

Khi cần áp dụng migration, chuẩn bị backup, xác nhận đúng project và chọn database nếu cần:

```powershell
.\track.ps1 migrate -Live
.\track.ps1 migrate -Live -Target backend
```

Hai dòng trên là hai lựa chọn. Lệnh mặc định chạy cả hai database. Nếu migration Auth 025/026 đang chờ, cần phê duyệt sau khi xem xét dữ liệu rồi thêm `-ApproveAuthCompaction`. Mỗi database có một transaction và lịch sử riêng. Trường hợp nhận lại database có schema cũ nhưng thiếu lịch sử, dùng phương án `-BootstrapExisting` của [script migration](../scripts/migrate.ps1) sau khi đã xác minh baseline trên đúng database.

## 4. Kiểm tra và xử lý sự cố

| Dấu hiệu | Kiểm tra |
| --- | --- |
| Container dừng hoặc chưa sẵn sàng | `.\track.ps1 status -Live`, sau đó `.\track.ps1 logs backend -Live` hoặc chọn dịch vụ liên quan. |
| Cloudflare báo `1033` | Kiểm tra connector, Windows Service hoặc `.runtime/track/tunnel.err.log`. |
| Cloudflare báo `502` | Kiểm tra các origin cục bộ và cấu hình ingress trỏ về cổng live ở bảng trên. |
| Auth v2 báo `AUTH_NOT_CONFIGURED` | Kiểm tra các tên biến bị thiếu mà `status -Live` báo. Kiểm tra gửi OTP bằng tài khoản thử nghiệm sau khi bổ sung cấu hình. |
| APK báo chữ ký không khớp | Build lại bằng `.\track.ps1 apk -Release` với keystore đã ký bản đang cài. |

Lệnh `start` chờ HTTP của các dịch vụ và thử kết nối PostgreSQL từ Backend và AI Service.
`status` đối chiếu riêng lịch sử migration. Kiểm tra đăng nhập, media có URL ký sẵn và xử lý video trên dữ liệu thử nghiệm trước khi đưa một bản cập nhật vào sử dụng.

## 5. Sao lưu và khôi phục

Trước khi cập nhật schema, chuẩn bị bản sao lưu đọc được của cả hai PostgreSQL, dữ liệu MinIO và thư mục `backend/static` đang gắn với live. Lưu riêng cấu hình live, tệp pháp lý và thông tin xác thực theo quyền vận hành. Kiểm thử phục hồi ở môi trường riêng. Khi cần quay về bản đã biết hoạt động, dùng image phù hợp với schema hoặc phục hồi database theo kế hoạch của bản phát hành. Lệnh `stop` giữ các volume.
