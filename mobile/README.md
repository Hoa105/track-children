# Mobile App — Track Children (Bé Lớn Khôn)

Bản Android release yêu cầu keystore riêng; không còn ký bằng debug key. TestFlight yêu cầu tài khoản Apple Developer và môi trường build macOS.

Test auth khi chưa có SMS/Google/Apple thật: chạy `scripts/run-auth-simulation.ps1` và `scripts/run-mobile-auth-simulation.ps1` từ gốc repository. Chế độ này chỉ dùng DB test và Flutter debug.

Ứng dụng Flutter cho phụ huynh và người chăm sóc trẻ.

Dùng [lệnh nhanh ở README gốc](../README.md#lệnh-nhanh) để chạy hệ thống
và build APK. Phần dưới phục vụ phát triển Flutter trực tiếp.

Bộ dữ liệu kiểm thử đồng bộ: xem [tài khoản mẫu và phạm vi mô phỏng](docs/demo-data.md). Trong app, mở **Cài đặt → Dữ liệu kiểm thử** để xem hoặc khôi phục bộ mẫu.

## 1. Cài đặt

```powershell
cd mobile
flutter pub get
```

*(Tùy chọn) Kiểm tra môi trường Flutter và thiết bị:*
```powershell
flutter doctor
flutter devices
```

## 2. Chạy ứng dụng

### Android thật qua USB: thiết lập kết nối trước mỗi lần chạy

Từ gốc repository, có thể build và cài APK debug qua USB bằng:

```powershell
.\track.ps1 apk
```

Lệnh dùng API của stack local ở cổng 18000 và thiết lập USB forwarding cho cả API
và MinIO. Khi có nhiều thiết bị, thêm `-DeviceId <serial>`. Để hot reload qua
`scripts/run-mobile-local.ps1`, truyền `-ApiBaseUrl http://127.0.0.1:18000/api/v1`
nếu dùng stack Docker local. Script phát triển trực tiếp mặc định dùng cổng 8000.

Nếu cần đồng bộ hồ sơ tạo cục bộ qua `PUT /dev/profiles`, chạy bản phát triển với `--dart-define=DEV_PROFILE_LINKING=true` và backend cấu hình `APP_ENV=local`, `DEV_AUTH=true`.

### Auth trên Chrome

Chạy bản web có bản sửa lỗi `ViewInsets cannot be negative` khi đóng bàn phím:

```powershell
# Từ gốc repository
.\scripts\run-web-local.ps1
```

Script chuẩn bị Web SDK riêng tại `mobile/.dart_tool/web_engine/`, áp dụng bản
sửa [Flutter #194020](https://github.com/flutter/flutter/pull/194020) cho engine
3.47.5, rồi biên dịch lại cả debug JS và kernel cho bản build web. SDK cài trên máy
không bị chỉnh sửa. Lần chuẩn bị tiếp theo dùng lại kết quả nếu engine không đổi.
Cấu hình VS Code **Mobile Chrome (API)** cũng dùng SDK này. Dừng phiên debug cũ
rồi chạy lại; hot reload/hot restart không thay thế engine đã tải trong trình duyệt.

Kiểm tra hồi quy của handler resize đã biên dịch:

```powershell
cd mobile
node tool/test_web_keyboard_fix.cjs
```

Nếu chạy `flutter run -d chrome` trực tiếp, công cụ vẫn dùng SDK gốc chưa có bản
sửa. Để build với SDK riêng sau khi chuẩn bị:

```powershell
flutter --local-engine-src-path=.dart_tool/web_engine/src --local-web-sdk=keyboard_fix build web
```

Auth trên web mặc định gọi `http://localhost:8000/api/v1`. Với stack Docker
local, truyền `--dart-define=API_BASE_URL=http://127.0.0.1:18000/api/v1` qua
`-FlutterArgs` của script web. Dùng `.\track.ps1 start` để nạp thay đổi trong
`.env.local` và `.\track.ps1 deploy` khi cần dựng lại image.
Mẫu local bật OTP preview cho kiểm thử nội bộ và cho phép CORS từ localhost.
Chọn **Mobile Chrome (API)** trong VS Code hoặc chạy trong thư mục `mobile`:

```bash
flutter run -d chrome --web-port 5174 --dart-define=DEMO_MODE=false
```

Sau khi đổi cấu hình, dừng và chạy lại app.

### Google trên Android

Chọn **Mobile Android (user 0)** hoặc **Mobile Android Emulator (API)** trong VS Code
và nhấn F5. Bước chuẩn bị tự đọc `GOOGLE_CLIENT_IDS` từ `backend/.env` rồi truyền
`GOOGLE_SERVER_CLIENT_ID` vào bản build Flutter. Cần đúng một Web OAuth client ID
trong danh sách; không xuất khóa bí mật backend sang app.

App có client ID công khai dự phòng tại `lib/config/google_oauth_config.dart`,
để nút Google vẫn nhận cấu hình khi chạy bằng `flutter run` không kèm dart define.
`GOOGLE_SERVER_CLIENT_ID` truyền lúc build sẽ ghi đè giá trị dự phòng.
Khi đổi OAuth project, chạy `scripts/run-google-local.ps1 -PrepareOnly` từ thư mục
gốc để đồng bộ file này với backend. File chỉ chứa client ID công khai, không chứa
client secret.

URL backend dự phòng nằm trong `lib/config/local_backend_config.dart` và được
script cập nhật cùng lúc với Google client ID. Chọn cấu hình Android thật sẽ
dùng `127.0.0.1:8000` và tự thiết lập `adb reverse`; cấu hình emulator dùng
`10.0.2.2:8000`. Không dùng địa chỉ emulator cho điện thoại thật.

Nếu chạy bằng terminal từ thư mục gốc:

```powershell
.\scripts\run-google-local.ps1
```

Khi thay client ID hoặc vừa sửa lỗi thiếu cấu hình, **dừng app và chạy lại hoàn toàn**;
hot reload/hot restart không cập nhật `--dart-define`. Cấu hình OAuth Android trên
Google Cloud cần khớp package `com.example.track_children` và SHA-1 của khóa ký app.

Hiện mặc định dùng **API xác thực thật**, cần backend tại cổng `8000`.
Android emulator dùng `http://10.0.2.2:8000/api/v1`. Với Android thật kết nối USB,
chạy `adb reverse tcp:8000 tcp:8000`, sau đó:

```powershell
flutter run --device-user 0 --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1
```

Backend cần migration, `AUTH_SECRET`, tài liệu pháp lý và webhook SMS để đăng ký/OTP.
Xem [hướng dẫn backend](../backend/README.md).

Để dùng **chế độ demo**, chạy `flutter run --dart-define=DEMO_MODE=true`.
Đăng nhập `demo@trackchildren.vn` / `TreXanh123` để xem Bảo An và Gia Linh;
hoặc `bo@trackchildren.vn` / `TreXanh123` để xem Minh Khang.
Đăng ký mới lưu cục bộ, OTP mẫu là `123456`; tài khoản mới chưa có hồ sơ bé.
Mỗi lần khởi động app cần đăng nhập lại. Các chỉnh sửa dữ liệu vẫn lưu trên thiết bị.
Nếu đã sửa bộ mẫu, dùng **Cài đặt → Dữ liệu kiểm thử → Khôi phục bộ dữ liệu test**.

Để bật lại xác thực API:
```powershell
flutter run --dart-define=DEMO_MODE=false --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```
Sau khi đổi chế độ, dừng và chạy lại ứng dụng.

- **Chạy trên thiết bị mặc định (hoặc máy ảo đang mở):**
  ```powershell
  flutter run
  ```

- **Chạy chỉ định thiết bị cụ thể:**
  ```powershell
  # Chạy trên Android, cài và mở app cho Owner (user 0):
  flutter run -d <android-device-id> --device-user 0

  # Preview nhanh trên trình duyệt Chrome:
  flutter run -d chrome

  # Chạy trên Windows desktop:
  flutter run -d windows
  ```

- **Chạy màn hình preview hồ sơ bé:**
  ```powershell
  flutter run -t tool/child_profile_preview.dart
  ```

*Phím tắt khi đang chạy:*
- `r`: Hot Reload (cập nhật UI tức thì)
- `R`: Hot Restart (khởi động lại app và nạp lại state)
- `q`: Dừng ứng dụng

## 3. Khắc phục lỗi & Phân tích

### Android báo `Error type 3: Activity class ...MainActivity does not exist`

Khi chạy trên máy thật bằng VS Code, chọn cấu hình **Mobile Android (user 0)** rồi nhấn F5. Cấu hình có sẵn khi mở thư mục gốc hoặc riêng thư mục `mobile`, và truyền `--device-user 0` cho Flutter để kiểm tra, cài đặt và mở app cho cùng một user, kể cả sau khi gỡ app rồi cài lại. Chọn thiết bị Android trước khi chạy cấu hình này. Với terminal, luôn dùng `flutter run -d <android-device-id> --device-user 0`; lệnh `flutter run` không kèm user vẫn có thể gặp lại lỗi trên máy nhiều user.

Nếu thiết bị có nhiều user (Owner/Khách), APK có thể được cài cho user khác với user đang chạy. Kiểm tra bằng:

```powershell
adb shell am get-current-user
adb shell pm list users
adb shell dumpsys package com.example.track_children
```

Nếu user hiện tại là `0` nhưng package có `User 0: ... installed=false`, đăng ký lại package có sẵn cho Owner rồi chạy Flutter với user cụ thể:

```powershell
adb shell cmd package install-existing --user 0 com.example.track_children
flutter run -d <android-device-id> --device-user 0
```

Nếu package chưa có trên thiết bị, cài APK cho đúng user:

```powershell
adb install --user 0 -r build/app/outputs/flutter-apk/app-debug.apk
```

Thay `0` bằng user đang dùng nếu cần; không cần gỡ ứng dụng hay xóa dữ liệu.

- **Kiểm tra cú pháp & linter:**
  ```powershell
  flutter analyze
  ```
