# Gộp CSDL AI vào PostgreSQL backend

Đích triển khai là `track_children` với schema `ai_vision`. Mặc định hệ thống
vẫn dùng hai database. Chọn `-SharedAiDatabase` để chạy cấu hình dùng chung.
Sau khi chuyển thành công, đặt `TRACK_SHARED_AI_ENABLED=true` trong tệp môi
trường của profile để các lần khởi động sau tự chọn database chung.
Giữ nguyên project Compose và volume `track_children_ai_videos` để các tác vụ
đang chờ vẫn truy cập được video. Profile `legacy-ai-db` giữ cấu hình của
database nguồn cho việc sao lưu và quay lui.

## Chuẩn bị và diễn tập

1. Sao lưu và thử khôi phục cả hai database. Với PowerShell, có thể ghi
   `pg_dump -Fc --file=...` trong từng container rồi dùng `docker cp` để lấy
   bản sao lưu nhị phân. Kiểm kê volume video và trạng thái các tác vụ.
2. Dùng bản sao nằm trong project thử nghiệm. Đối chiếu lịch sử migration
   backend với checkout trước. Database AI nguồn phải đã áp dụng
   `008_remove_unused_storage`. Nếu có migration `007_child_deletion`, nguồn
   phải có thêm cả `ai_vision.deleted_children` và `ai_vision.deleted_child_videos`.
3. Chuẩn bị các biến cho tiến trình vận hành từ nguồn bí mật.
   - `TRACK_SHARED_ADMIN_DSN` là DSN của tài khoản quản trị database backend.
   - `TRACK_LEGACY_AI_DSN` là DSN có quyền đọc database AI cũ.
   - `TRACK_SHARED_AI_DATABASE_URL` nằm trong tệp môi trường của profile
     Compose đã chọn, có định dạng
     `postgresql://track_children_ai_app:<mật-khẩu-đã-URL-encode>@db:5432/track_children`.
     AI service dùng vai trò này để đọc và ghi các bảng AI. Truyền cùng biến
     này cho script vận hành. `prepare` dùng mật khẩu từ URL để tạo vai trò
     mới. Có thể truyền `TRACK_SHARED_AI_DB_PASSWORD` riêng khi cấp vai trò.
     Với vai trò đã có, `prepare` giữ nguyên mật khẩu.

Chạy script bằng Python có `psycopg2` và kết nối được cả hai database. Khi các
cổng PostgreSQL không được công bố ra máy chủ, chạy script trong container tạm
trên mạng Compose của project, chẳng hạn image backend có sẵn `psycopg2`. Chuyển
các biến môi trường bằng tên biến, gắn các thư mục `scripts`,
`ai-service/migrations` và `ai-service/migrations-shared` ở chế độ chỉ đọc.
Trong mạng Compose, dùng tên host `db` và `ai-db` cho DSN quản trị và DSN nguồn.

```powershell
.\.venv\Scripts\python.exe scripts/merge_ai_database.py prepare
.\.venv\Scripts\python.exe scripts/merge_ai_database.py copy
.\.venv\Scripts\python.exe scripts/merge_ai_database.py audit
.\.venv\Scripts\python.exe scripts/merge_ai_database.py preflight
```

`prepare` dựng cấu trúc AI hiện hành và ghi phiên bản trong
`ai_vision.schema_migrations`. `copy` đọc nguồn bằng một snapshot thống nhất,
sao chép các bảng nghiệp vụ và hai bảng dọn xóa nếu có trong một transaction
đích. Dữ liệu được đối chiếu theo khóa chính, kể cả khóa ghép của đường dẫn
video. Lệnh có thể chạy lại khi đích vẫn giống nguồn. Nếu đích đã bị thay đổi,
lệnh báo lỗi và hoàn tác transaction. Dữ liệu tạm trong quá trình đối chiếu
được ghi trong thư mục tạm của tiến trình, cần dùng môi trường được phép xử lý
dữ liệu trẻ. `audit` chỉ báo số lượng tham chiếu thiếu hoặc sai.
`preflight` dùng kết nối chỉ đọc để xác nhận tài khoản AI trỏ vào đúng
database đã đối soát, đọc được các bảng AI và thiếu quyền trực tiếp trên
các bảng tài khoản, hồ sơ trẻ và nhật ký.

## Chuyển kết nối

1. Trong cửa sổ chuyển đổi, tạm dừng AI service, backend và worker có thể ghi
   hoặc xóa hồ sơ, tài khoản, nhật ký liên quan. Giữ hai PostgreSQL và volume
   video. Kiểm tra checksum của bản sao lưu đã thử khôi phục. Nếu nguồn đã
   nhận thêm ghi sau bản sao đó, tạo bản mới và thử khôi phục trước khi tiếp tục.
   Chạy `prepare`, `copy`, `audit` và `preflight` trên đích chưa mở ghi.
   Nếu bản sao diễn tập đã khác dữ liệu nguồn, dùng đích sạch cho lần chuyển thật.
2. Chọn profile và project đang vận hành. Thêm `-Live` khi cần. Giữ chế độ
   bảo trì ở đầu vào công khai trong lúc triển khai, kể cả khi Cloudflare
   tunnel đã kết nối. Cho phép ứng dụng nhận lưu lượng ghi sau khi kiểm tra
   riêng kết nối, dữ liệu cũ và một tác vụ AI thử nghiệm.

   ```powershell
   .\track.ps1 deploy -SharedAiDatabase
   .\track.ps1 status -SharedAiDatabase
   ```

3. Kiểm tra kết quả cũ, tạo tác vụ mới, nhận kết quả, tổng hợp tiến độ, đồng bộ
   nhật ký và quyền truy cập một hồ sơ thử nghiệm. Đối chiếu các tác vụ từng
   ở trạng thái `running`. Worker hiện hành sẽ xét đưa chúng về hàng đợi khi
   quá ngưỡng chờ. Theo dõi lỗi PostgreSQL và độ trễ của cả backend lẫn AI.

## Áp khóa ngoại sau khi ổn định

```powershell
.\.venv\Scripts\python.exe scripts/merge_ai_database.py audit
.\.venv\Scripts\python.exe scripts/merge_ai_database.py constraints
.\.venv\Scripts\python.exe scripts/merge_ai_database.py preflight --require-constraints
```

Chạy `constraints` trong cửa sổ bảo trì. DDL kiểm tra dữ liệu và có thể chặn
ghi trong lúc thêm khóa ngoại. Bước này hoàn tác toàn bộ nếu phát hiện khóa
ngoại thiếu, lượt phân tích khác trẻ, ID trùng hoặc lỗi backfill.

- `child_id` và `requested_by` dùng `NO ACTION`. Trước khi xóa cứng hồ sơ
  hoặc tài khoản còn được AI tham chiếu, phải hoàn tất xử lý dữ liệu phụ thuộc.
- Bảng nối `progress_review_insights` đảm bảo lượt phân tích và bản tổng hợp
  thuộc cùng một trẻ. `insight_ids` vẫn phục vụ hợp đồng API và tra cứu bản
  tổng hợp hiện hành. Trigger cập nhật bảng nối trong cùng transaction.
- `activity_id` và `insight_id` chỉ được xác định khi tìm được bản ghi tương
  ứng. Nhật ký giữ bản sao JSON khi chỉ xóa một kết quả nguồn. Khi xóa hồ sơ
  trẻ, worker dọn các kết quả, bản sao nhật ký và video qua hàng đợi bền vững.
  Phải bật worker AI để hàng đợi được xử lý.
- Dấu hồ sơ đã xóa vẫn chặn tác vụ AI mới sau khi dọn video. Các đường dẫn
  chờ xử lý từ database AI cũ được nạp vào hàng đợi dùng chung. Sau khi xóa
  tệp thành công, worker xác nhận ở cả hai hàng đợi.

## Quay lui

Trước lần ghi đầu tiên trên đích, dừng dịch vụ rồi chạy lại cấu hình cũ với
`-LegacyAiDatabase` và giữ nguyên các volume. Sau khi đích đã nhận ghi, dừng
các luồng ghi, chụp cả hai phía và đối soát cập nhật lẫn thao tác xóa trước
khi đổi kết nối. Sau khi đã thêm FK và hàng đợi xóa, việc quay lui còn cần
xử lý các tác vụ dọn đã chạy hoặc đang chờ. Giữ database nguồn và bản sao
lưu cho đến khi hoàn tất đối soát và chốt kết quả vận hành.

## Chạy hồi quy trên CSDL chung

Chạy tại thư mục gốc repo, với Docker và môi trường Python dành cho backend.

```powershell
.\.venv\Scripts\python.exe scripts/test_shared_regression.py --suite database
.\.venv\Scripts\python.exe scripts/test_shared_regression.py --suite full
```

- `database` chạy nâng cấp từ nguồn có dữ liệu, rollback khi lệch dữ liệu, kiểm
  tra quyền và dọn xóa. Bộ này còn cài mới CSDL chung và thử hai worker nhận
  cùng hàng đợi, cùng việc thu hồi tác vụ quá hạn sau khi worker khởi động lại.
- `backend` chạy các kiểm tra CSDL và Backend. Khi cần chạy lại một nhóm lỗi,
  truyền `--backend-path test_auth_v2.py` hoặc lặp lại tham số với tên file
  dưới `backend/tests`. Báo cáo ghi lại các đường dẫn được chọn.
- `full` chạy thêm Backend trên các database nhân bản từ schema dùng chung,
  AI repository trên database kiểm thử riêng, MinIO tạm và bộ test/build Admin
  Web cùng Flutter test/analyze. Chuẩn bị dependencies Admin Web, cache Flutter
  và image `track-children-ai-service:latest` có sẵn bộ phụ thuộc AI. Có thể
  chọn image tương thích khác bằng `--ai-image`.

Runner tự tạo container riêng với cổng localhost ngẫu nhiên, dùng dữ liệu giả
lập và ghi log, JUnit, `summary.json` vào `.runtime/shared-regression`. Mỗi
bộ test có lỗi hoặc bị bỏ qua sẽ làm lệnh trả mã lỗi. Các ca Flutter cần API
thật và các luồng xuyên dịch vụ trên staging vẫn cần runner E2E tương ứng.
