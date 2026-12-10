# Admin Web

React + Vite, CSS thuần (`src/styles.css`).

Dùng [lệnh nhanh ở README gốc](../README.md#lệnh-nhanh) để chạy bản build Admin Web
qua Nginx. Vite dùng khi phát triển giao diện trực tiếp.

```powershell
npm ci
npm run dev      # http://localhost:5173
```

Vite chuyển tiếp `/api/backend` đến `BACKEND_URL`, mặc định là `http://localhost:8000`.

## Khắc phục lỗi Vite proxy `ECONNREFUSED`

Nếu log báo `ECONNREFUSED`, kiểm tra Backend tại địa chỉ `BACKEND_URL`.
Để dùng Backend của stack Docker local với Vite, chạy
`.\track.ps1 start` ở thư mục gốc, rồi mở Vite từ `admin-web/`.

```powershell
$env:BACKEND_URL = "http://127.0.0.1:18000"
npm run dev
```

## Cấu trúc

```text
src/
├── app/
│   ├── App.jsx           # Khung trang, sidebar, router theo hash (#/users)
│   └── navigation.js     # Menu: đường dẫn, quyền, bảng DB, chức năng cần có
├── core/                 # api.js, auth.jsx + authApi.js (đăng nhập), session.js (vai trò & quyền), useHashRoute.js
├── shared/               # Icon, component UI dùng chung
└── features/<feature>/   # Mỗi màn hình một thư mục
```

- Authentication uses backend `/admin/auth/*` through `/api/backend`.
  OpenAPI contract: `docs/api/admin-auth.openapi.yaml`; setup: `docs/api/admin-auth.md`.
  No demo account can log in. Create an actual super admin after migration 011.
  Password-reset/invitation screens are not connected and show an explicit error.
- Mục menu chỉ hiển thị khi admin có `permission` tương ứng (mã trong `admin.permissions`).
- Các màn hiện tại được ánh xạ trực tiếp qua `pages` và `detailPages` trong `src/app/App.jsx`;
  khi thêm mục mới ở `navigation.js`, đăng ký component tương ứng trong `App.jsx`.

## Đánh giá phát triển

Hai mục: **Bộ câu hỏi phát triển**, **Lời khuyên phát triển**. Hướng dẫn thiết lập, trạng thái, nhập/xuất và kiểm thử: [assessment-admin-implementation.md](../docs/assessment-admin-implementation.md).
