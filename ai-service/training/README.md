# Train model chấm điểm 12 bài vận động thô K-DST

Model nhận chuỗi khung xương của bé, chấm 3 mức (chưa làm được / làm được nhưng loạng choạng / làm vững) cho bài phụ huynh đã chọn, và đoán xem video là bài nào. Kết quả chạy bằng `onnxruntime` trong ai-service, **không cần gọi API ngoài**.

## Dataset

Multiview child motor development dataset (Kim et al., GigaScience 2023), GigaDB [10.5524/102382](https://doi.org/10.5524/102382), giấy phép **CC0**.

- Ghi nhận lịch sử nêu 399 mã trẻ và phần tóm tắt bài báo nêu 339. Cần đối chiếu nguồn gốc trước khi xác định số cá nhân duy nhất. Ba nhóm A/B/C bao phủ các mốc 20–71 tháng, mỗi nhóm có 4 bài trong `app/kdst/items.py`.
- Khung xương OpenPose BODY_25. Mỗi bài được quay 3 góc: chính diện, phải 45°, trái 45°.
- Mỗi file là một lần thử ở một góc, được chuyên gia chấm Bad / Good / Perfect.

## Cách chạy

```powershell
# 1. Môi trường riêng (ngoài repo)
py -3.12 -m venv C:\ml\venv
C:\ml\venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cu126
C:\ml\venv\Scripts\pip install -r training/requirements.txt

# 2. Tải dữ liệu (khoảng 730 MB)
$base = "https://s3.ap-northeast-1.wasabisys.com/gigadb-datasets/live/pub/10.5524/102001_103000/102382"
foreach ($f in "A_skel.zip","B_skel.zip","C_skel.zip") { curl.exe -L --retry 5 -C - -o "C:\ml\kdst-data\$f" "$base/$f" }

# 3. Chạy từ thư mục ai-service
C:\ml\venv\Scripts\python -m training.kdst.prepare --data-dir C:/ml/kdst-data --out C:/ml/kdst-data/kdst_v1.npz
C:\ml\venv\Scripts\python -m training.kdst.train --data C:/ml/kdst-data/kdst_v1.npz --out C:/ml/runs/kdst_v1
C:\ml\venv\Scripts\python -m training.kdst.export --run C:/ml/runs/kdst_v1 --out models/kdst --version kdst_v1
```

Riêng `models/kdst/` được commit (khoảng 2 MB), để build image ai-service không cần train lại. Các model MediaPipe trong `models/` vẫn bị ignore.

## Thiết kế

| Bước | File | Ghi chú |
|---|---|---|
| Định dạng chung | `app/kdst/skeleton.py` | 21 khớp có ở cả BODY_25 lẫn MediaPipe (COCO-17 + gót + mũi chân). Kênh `(x, y, mask)` |
| Chọn bé khi có nhiều người | `skeleton.pick_child` | Cùng quy tắc với `app/pose/landmarks.py` |
| Chuẩn hóa | `skeleton.normalize` | Gốc = hông trung bình của cả chuỗi; đơn vị = chiều dài thân |
| Chia dữ liệu | `kdst/prepare.py` | 70 / 15 / 15 **theo trẻ**, trong từng nhóm tuổi, seed 100 |
| Model | `kdst/model.py` | ST-GCN 6 khối, khoảng 0,5 triệu tham số (đủ nhỏ để train bằng CPU); 12 đầu chấm điểm + 1 đầu nhận diện bài |
| Train | `kdst/train.py` | Tăng cường dữ liệu: cắt đoạn, lật trái↔phải, xoay ±10°, co giãn, che khớp. Trọng số lớp, chọn checkpoint theo macro-F1 trên tập val |
| Đánh giá | `kdst/metrics.py` | So với baseline "luôn đoán mức phổ biến nhất"; có bảng ngưỡng tin cậy so với độ phủ |

Mỗi mẫu train chỉ dùng **một góc quay**, giống video quay bằng một điện thoại trong app. Bài báo gốc đạt 88–96% khi dùng nhiều góc, nhưng con số đó không áp dụng được cho trường hợp một góc.

Kết quả lần train gần nhất: xem `RESULTS.md`.

## Đánh giá lại mô hình đóng băng

Chạy từ `ai-service`, với NPZ gốc đã chia tập và ONNX đi kèm đúng metadata.

```powershell
python -m training.kdst.evaluate --data C:/ml/kdst-data/kdst_v1.npz --onnx models/kdst/kdst_v1.onnx --meta models/kdst/kdst_v1.json --provenance C:/ml/kdst-data/provenance.json --legacy-report C:/ml/runs/kdst_v1/report.json --out C:/ml/runs/kdst_rv02_rv03
```

`--legacy-report` có thể bỏ qua, ghép `--checkpoint C:/ml/runs/kdst_v1/best.pt` để đo parity với ONNX khi có checkpoint gốc và PyTorch, hoặc chỉ dùng checkpoint cùng metadata để đánh giá PyTorch. Khi có cả hai engine, ONNX là engine chính và mỗi engine có chỉ số riêng. Dùng một thư mục đầu ra mới cho mỗi lượt. Tiện ích chỉ chạy suy luận trên CPU và đọc ngưỡng từ JSON metadata.

Tệp provenance do nhóm lưu trữ artifact xác nhận. Điền `normalization_version`, `test_threshold_used` (`yes`, `no` hoặc `unknown`) và từ điển `sha256` có các khóa `data`, `meta`, `onnx` và `checkpoint` theo artifact thực sự dùng. Phiên bản chuẩn hóa của NPZ legacy được đối chiếu bằng provenance. Hash được dùng để khớp các tệp với hồ sơ này. Trùng mã trẻ hoặc skeleton giữa split, trùng khóa lần thử/góc quay, thiếu lớp Train, thiếu provenance hoặc artifact làm lượt chạy trả `BLOCKED`. Đầu ra ghi thống kê tổng hợp và không ghi mã trẻ, skeleton hay dự đoán từng mẫu.

| Chỉ số | Cách đọc |
| --- | --- |
| Accuracy | Báo cùng cả micro theo mẫu và mean-per-item cho model và baseline majority Train-only. Baseline chọn index lớp nhỏ nhất khi hòa. |
| Macro-F1 | Báo global Macro-F1 trên ba lớp từ ma trận gộp. Alias `macro_f1` vẫn là trung bình qua bài của macro-F1 chỉ tính lớp có support thật, giữ nguyên tiêu chí chọn checkpoint. |
| Coverage và Selective Accuracy | Dòng `score_only` chỉ lọc Score Head của bài đã chọn. Dòng `joint` yêu cầu thêm Item Head đúng bài. Selective Accuracy trả `null` khi không có mẫu được chấp nhận. |
| Ngưỡng triển khai | Đọc `min_confidence` từ metadata. Bảng Val mô tả các ngưỡng. Bảng Test nhiều ngưỡng là phân tích hồi cứu. |

Lượt chạy hợp lệ tạo `manifest.json`, thống kê split, report JSON, các bảng CSV, `parity.json`, `run.log` và `results.md`. Đây là đánh giá trên skeleton OpenPose đã chuẩn hóa với một lần thử ở một góc, giả định bài chọn đúng. Độ bao phủ của video MediaPipe cần đo riêng, gồm nhận diện cơ thể và kiểm tra chất lượng video.

## Dùng trong ai-service

`app/kdst/items.py` và `app/kdst/skeleton.py` dùng chung cho cả lúc train lẫn lúc chạy thật, nên video phụ huynh được xử lý đúng như dữ liệu train.

1. Admin chọn **Bài K-DST** cho hoạt động (cột `activity.activities.kdst_item`, migration backend 016).
2. Backend gửi `kdstItem` kèm video sang ai-service.
3. ai-service (`app/insights/service.py`) chạy MediaPipe một lần, rồi dùng `app/kdst/scorer.py` (onnxruntime) để chấm.
4. Nếu model đủ tin cậy (đúng bài và xác suất ≥ `min_confidence`), ai-service trả nhận xét mẫu `app/kdst/templates.py` và **không gọi API**.
5. Nếu model từ chối video, ai-service trả lý do và hướng dẫn tùy chọn cho ba mẹ. Nếu bộ phân tích chưa chạy được, ai-service báo tình trạng hệ thống. Cả hai trường hợp đều trả `canAssess=false`.
6. Kết quả chấm luôn được lưu ở `ai_vision.diary_video_insights.kdst_assessment` (migration ai 005), không trả cho mobile.

Train model mới (ví dụ `kdst_v2`): xuất ra `models/kdst/`, rồi đặt `KDST_MODEL_PATH=./models/kdst/kdst_v2.onnx`. Nếu sửa `skeleton.normalize`, phải tăng `NORMALIZATION_VERSION` và train lại; ai-service sẽ từ chối nạp model có version chuẩn hóa không khớp.
