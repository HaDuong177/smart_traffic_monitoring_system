# Smart Traffic Monitoring System Project

> Hệ thống giám sát giao thông thông minh — Nhận diện phương tiện và Biển số xe Việt Nam.

Repository chứa mã nguồn, cấu hình, bộ trọng số và các script huấn luyện/suy luận cho hệ thống thị giác máy tính đa tầng (**Cascaded 3-Stage Vision Pipeline**): phát hiện phương tiện, bám vết theo thời gian thực, định vị biển số và đọc ký tự (OCR) biển số xe Việt Nam từ ảnh hoặc video/luồng camera giám sát.

---

## Kiến trúc và Luồng xử lý

Hệ thống sử dụng kiến trúc 3 tầng mô hình học sâu nối tiếp kết hợp thuật toán Tracking và Voting theo thời gian:

```text
Ảnh / Từng frame video (VideoReader prefetch đa luồng)
  ├── [Tầng 1] YOLO11s phát hiện phương tiện (6 lớp Mapillary)
  │     └── BoT-SORT + ReID (yolo11n-cls) gán Track ID, lọc: car, motorcycle, bus, truck
  │           └── Crop vùng xe (+10% padding)
  ├── [Tầng 2] YOLO11l / OBB định vị biển số trên thân xe
  │     └── Affine deskew (nắn thẳng nếu OBB) + lọc chất lượng (min_width/height, độ mờ)
  │           └── Crop tấm biển số (+10% padding)
  ├── [Tầng 3] YOLO11s OCR nhận diện từng ký tự (31 lớp: 0-9, A-Z)
  │     └── Phân dòng (1 hoặc 2 hàng) & sắp xếp trái sang phải
  └── [Hậu xử lý] Kiểm định định dạng biển số Việt Nam (Regex) + Temporal Voting theo Track ID
        └── Đầu ra: results.json, annotated.mp4, performance.json, crops/
```

---

## Mô hình và Dữ liệu hiện tại

Dự án hiện sử dụng bộ 3 mô hình đã được huấn luyện và tích hợp qua file cấu hình [`pipeline/configs/pipeline_custom.yaml`](pipeline/configs/pipeline_custom.yaml):

| Tầng | Vai trò | Kiến trúc | Bộ dữ liệu huấn luyện | Trọng số hiện tại | Hiệu năng kiểm thử |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Tầng 1** | Nhận diện phương tiện | `YOLO11s` | Mapillary 6 lớp (`C:\mapillary_yolo_human_vehicles\mapillary_yolo_human_vehicles` — 25,000 ảnh, 245,700 bbox) | `C:\vehicle_train_runs\yolo11s_mapillary_vehicle\weights\best.pt` | `car`: mAP50 = **65.4%**, $F_1$ = **67.3%**; Weighted-$F_1$ = **60.03%** (~50 FPS trên RTX 3050) |
| **Tầng 2** | Định vị biển số | `YOLO11l` | MorseTech License Plate | `weights/plate/pt/plate__yolo11l__morsetech-huggingface-v1l.pt` | Bắt chính xác biển số trong vùng crop xe |
| **Tầng 3** | Nhận diện ký tự OCR | `YOLO11s` | Vietnamese Plate Chars (`D:\plate_char_dataset\dataset` — 3,658 ảnh, 31 lớp `0-9`, `A-Z`) | `D:\plate_char_dataset\train_runs\yolo11s_plate_char\weights\best.pt` | mAP50 = **99.03%**, Precision = **98.34%**, Recall = **98.41%** |
| **Tracker** | Bám vết đối tượng | `BoT-SORT` + `yolo11n-cls.pt` | Pretrained ReID | `yolo11n-cls.pt` (`pipeline/configs/botsort_custom.yaml`) | Giữ ổn định Track ID qua nhiều khung hình |

---

## Hai phiên bản Pipeline

| Thành phần | Mục đích | Khả năng chính |
| :--- | :--- | :--- |
| `pipeline_minimal/` | Đọc trước để hiểu luồng cơ bản | Video, YOLO/BoT-SORT, affine deskew, đọc ký tự, vote theo track, JSON và video annotate |
| `pipeline/` | Bản đầy đủ để chạy và tích hợp | Ảnh/video/HTTP/RTSP, OBB hoặc bbox, micro-batch, prefetch, profiling, crop, phát hiện biển không OCR, output schema đầy đủ, API worker và test |

> Hai package cùng cung cấp Python module tên `plate_pipeline`, vì vậy không cài cả hai vào cùng một môi trường Python.

---

## Cấu trúc Repository

```text
smart_traffic_monitoring_system/
├── pipeline/                        # Pipeline đầy đủ cho vận hành thực tế
│   ├── src/plate_pipeline/          # Core modules (config, models, tracking, plate_reader, aggregation, video, drawing)
│   └── configs/                     # Cấu hình YAML (pipeline_custom.yaml, botsort_custom.yaml)
├── pipeline_minimal/                # Pipeline tối giản để đọc hiểu kiến trúc
├── API/                             # Pull worker và local HTTP API (FastAPI)
├── weights/                         # Checkpoint .pt (plate detector, object...)
├── notebooks/                       # Notebook kiểm tra dữ liệu (test.ipynb) & huấn luyện Colab
├── runs/                            # Thư mục lưu kết quả suy luận (results.json, annotated.mp4, crops/)
├── samples/                         # Video mẫu để smoke test CLI (demo.mp4)
├── docs/                            # Tài liệu kỹ thuật, hình minh họa, script tạo DOCX
├── tools/                           # Công cụ chuyển đổi và gán nhãn dữ liệu Mapillary / YOLO
├── scripts/                         # Script cài đặt và preflight check
├── train_vehicle.py                 # Script huấn luyện YOLO11s nhận diện phương tiện (Mapillary 6 lớp)
├── train_ocr.py                     # Script huấn luyện YOLO11s nhận diện ký tự biển số (31 lớp)
├── eval_test.py                     # Đánh giá mô hình OCR trên tập test
├── predict_plate.py                 # Nhận diện nhanh biển số trên 1 ảnh biển số đơn lẻ
├── compare_runs.py                  # So sánh hai kết quả chạy (runs)
├── convert_pipeline_to_tensorrt.py  # Build/validate TensorRT engine có manifest
├── yolo11n-cls.pt                   # Model ReID cho BoT-SORT tracker
└── requirements.txt                 # Danh sách thư viện phụ thuộc
```

---

## Yêu cầu & Cài đặt

* Python 3.11 hoặc 3.12.
* GPU NVIDIA hỗ trợ CUDA (đã kiểm thử với PyTorch `2.5.1+cu121` / `2.6.0+cu124`, Ultralytics `8.4.x` trên RTX 3050 Laptop 4GB VRAM).

### Cài đặt gói `plate_pipeline` ở chế độ editable

Đứng tại thư mục gốc `smart_traffic_monitoring_system`:

```powershell
# Nếu dùng môi trường Python hiện tại (đã có PyTorch & Ultralytics):
pip install -e .\pipeline --no-deps

# Hoặc cài mới hoàn toàn qua virtual environment:
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .\pipeline
.\.venv\Scripts\python.exe scripts\preflight.py
```

*(Tất cả lệnh chạy dưới đây giả định terminal đang đứng tại thư mục gốc của repository để Ultralytics resolve đúng `yolo11n-cls.pt` cho BoT-SORT).*

---

## Hướng dẫn chạy suy luận (Inference)

### 1. Chạy toàn bộ pipeline với bộ mô hình đã huấn luyện (`pipeline_custom.yaml`)

Chạy trên video mẫu `samples\demo.mp4`:

```powershell
python -m plate_pipeline `
  --input "samples\demo.mp4" `
  --output "runs\test_demo" `
  --config "pipeline\configs\pipeline_custom.yaml" `
  --device 0 `
  --save-video `
  --save-crops
```

Chạy trên ảnh đơn lẻ:

```powershell
python -m plate_pipeline `
  --image "path\to\image.jpg" `
  --output "runs\images" `
  --config "pipeline\configs\pipeline_custom.yaml" `
  --device 0
```

Chạy luồng camera RTSP / HTTP:

```powershell
python -m plate_pipeline `
  --input "rtsp://user:password@host/stream" `
  --output "runs\streams" `
  --config "pipeline\configs\pipeline_custom.yaml" `
  --device 0
```

> [!TIP]
> **Lưu ý về hướng video camera**: Nếu video đầu vào được quay theo khung dọc (portrait 9:16) nhưng lưu trong container ngang `1280×720` (bị xoay nghiêng 90°), cần xoay khung hình về phương thẳng đứng (`cv2.ROTATE_90_COUNTERCLOCKWISE`) trước khi đưa vào pipeline để đảm bảo mô hình xe, biển số và OCR đạt độ chính xác cao nhất.

### 2. Các cờ CLI chính của `plate_pipeline`

| Cờ | Bắt buộc | Ý nghĩa |
| :--- | :---: | :--- |
| `--input PATH_OR_URL` | Một trong hai nguồn | Video local, URL HTTP, RTSP hoặc RTMP |
| `--image PATH` | Một trong hai nguồn | Ảnh local; không dùng cùng `--input` |
| `--output DIR` | Có | Thư mục gốc; mỗi lần chạy tạo một thư mục con theo tên file và thời gian UTC |
| `--config PATH` | Có | Đường dẫn file cấu hình YAML |
| `--device cpu\|0\|1...` | Không | Ghi đè thiết bị suy luận trong YAML |
| `--detect-plates-only` | Không | Chỉ định vị xe và biển số, không nạp/chạy OCR |
| `--save-crops` | Không | Lưu ảnh crop phương tiện vào thư mục `crops/` |
| `--save-video` | Không | Chạy Pass 2 để render và xuất video `annotated.mp4` |

### 3. Cấu trúc kết quả đầu ra

Mỗi lượt chạy tạo một thư mục `runs/<output>/<tên_video>_<UTC>/` gồm:
* **`results.json`**: Danh sách các đối tượng theo dõi (`object_id`, `class`, `note` chứa biển số đọc được hoặc `"unknown"`, `start_time_ms`, `end_time_ms`, `detections` theo từng frame).
* **`annotated.mp4`**: Video đã vẽ bounding box theo màu phân loại và nhãn biển số (khi bật `--save-video`).
* **`performance.json`**: Thông số thời gian từng công đoạn và tốc độ FPS.
* **`crops/`**: Ảnh crop các phương tiện được theo dõi (khi bật `--save-crops`).

### 4. Dự đoán nhanh trên 1 ảnh biển số đơn lẻ

```powershell
python predict_plate.py --image "D:\plate_char_dataset\dataset\images\test\20250818_170019_554.jpg"
```

---

## Huấn luyện và Kiểm tra dữ liệu

### 1. Kiểm tra & trực quan hóa dữ liệu Mapillary

Mở và chạy các cell trong notebook [`notebooks/test.ipynb`](notebooks/test.ipynb) để kiểm tra số lượng ảnh/nhãn, tính toàn vẹn, phân bổ 6 lớp, kích thước bbox và vẽ mẫu bounding box trực quan.

### 2. Huấn luyện lại mô hình phương tiện (Vehicle Detection)

```powershell
python train_vehicle.py `
  --data "C:\mapillary_yolo_human_vehicles\mapillary_yolo_human_vehicles\data.yaml" `
  --model yolo11s.pt `
  --epochs 30 `
  --batch 8 `
  --imgsz 640 `
  --device 0
```

### 3. Huấn luyện lại mô hình đọc ký tự biển số (Character OCR)

```powershell
python train_ocr.py `
  --data "D:\plate_char_dataset\dataset\data.yaml" `
  --model yolo11s.pt `
  --epochs 50 `
  --batch 8 `
  --imgsz 640 `
  --device 0
```

Đánh giá lại trên tập test:

```powershell
python eval_test.py
```

---

## Các file cấu hình YAML đang sử dụng (`pipeline/configs/`)

| File cấu hình | Mục đích sử dụng |
| :--- | :--- |
| `pipeline_custom.yaml` | **Cấu hình chính của dự án**: kết hợp `YOLO11s` Mapillary + `YOLO11l` Plate + `YOLO11s` OCR 31 lớp + `botsort_custom.yaml` |
| `botsort_custom.yaml` | **Cấu hình tracker BoT-SORT**: bật ReID (`with_reid: true`, `model: yolo11n-cls.pt`) để giữ Track ID ổn định |

---

## Chuyển model sang TensorRT

Luôn build engine trên chính GPU đích để tối ưu tốc độ:

```powershell
# Kiểm tra kế hoạch build (dry-run):
python convert_pipeline_to_tensorrt.py --dry-run

# Build toàn bộ engine FP16:
python convert_pipeline_to_tensorrt.py `
  --roles object plate characters `
  --device 0 `
  --workspace 1 `
  --force

# Kiểm tra manifest, SHA-256 và tương thích GPU:
python convert_pipeline_to_tensorrt.py `
  --roles object plate characters `
  --device 0 `
  --workspace 1 `
  --validate
```

---

## API Worker

Copy `.env.example` thành `.env` để tham khảo các biến môi trường cần thiết, sau đó thiết lập biến môi trường và chạy worker hoặc HTTP server:

```powershell
$env:AI_API_BASE_URL="http://127.0.0.1"
$env:AI_API_USERNAME="replace_me"
$env:AI_API_PASSWORD="replace_me"
$env:AI_DEVICE="0"

python API\process_video_api_gpu.py --dry-run
python API\process_video_api_gpu.py --serve --host 0.0.0.0 --port 8000
```

---

## Kiểm thử (Testing)

```powershell
python -m pytest -q pipeline\tests API\tests
python convert_pipeline_to_tensorrt.py --dry-run
python scripts\preflight.py
```

---

## Lỗi thường gặp & Khắc phục

* **`with_reid must be enabled for the portable tracker`**: Đảm bảo file tracker YAML (như `botsort_custom.yaml`) bật `with_reid: true` và chạy lệnh từ thư mục gốc `smart_traffic_monitoring_system` nơi có `yolo11n-cls.pt`.
* **Lỗi thiếu đường dẫn trong `data.yaml`**: Nếu di chuyển dữ liệu sang máy khác hoặc ổ đĩa khác, cập nhật lại trường `path:` trong `data.yaml` về đúng đường dẫn tuyệt đối trên máy hiện tại.
* **Tràn VRAM khi train/inference**: Giảm `batch` xuống `4` hoặc `8` (khi train trên GPU 4GB VRAM) hoặc bật `precision: fp16` trong config YAML.
* **Không nhận diện được biển số trên video quay dọc**: Kiểm tra xem khung hình video có bị xoay ngang 90° không; xoay video về phương thẳng đứng trước khi chạy pipeline.
