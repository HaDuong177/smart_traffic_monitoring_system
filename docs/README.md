# Tài liệu kỹ thuật

Thư mục này chứa tài liệu DOCX, hình minh họa, output mẫu và mã tạo lại tài
liệu. Các script lấy root repository từ vị trí của chính file, không phụ thuộc
ổ đĩa hay thư mục clone.

Các tài liệu chính:

- `TAI_LIEU_KY_THUAT_YOLO_MAPILLARY_BIEN_SO.docx`: tài liệu kỹ thuật và huấn
  luyện model.
- `Tài liệu kỹ thuật - phần AI.docx`: tài liệu bàn giao phần pipeline AI.
- `_generated_assets/`: ảnh, biểu đồ và kết quả minh họa.

Tạo sơ đồ/hình minh họa bằng checkpoint đóng gói:

```powershell
.\.venv\Scripts\python.exe docs\generate_ai_pipeline_visuals.py
```

Một số tài liệu huấn luyện cần dataset và `results.csv` không nằm trong Git.
Mặc định script tìm chúng dưới `data/datasets/` và `runs/train/`. Có thể ghi đè
bằng biến môi trường:

```powershell
$env:VMS_DOC_DATASET="data\datasets\mapillary_yolo_human_vehicles_yolo_v2"
$env:VMS_DOC_TRAIN_RUN="runs\train\yolo26l_mapillary6_v2_1280p_stage2"
.\.venv\Scripts\python.exe docs\generate_technical_document.py
```

Dependency tạo tài liệu đã nằm trong `../requirements.txt`. Nội dung hướng dẫn
huấn luyện dùng đường dẫn tương đối như `data/datasets`, `runs/train`,
`weights`, `pipeline` và `samples`.

