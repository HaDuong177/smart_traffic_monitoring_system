# Supporting tools

- `dataset/convert_mapillary_to_yolo_no_group.py`: đổi polygon Mapillary Vistas
  sang YOLO detection sáu lớp; mặc định dry-run, chỉ ghi khi có `--execute`.
- `dataset/annotate_*.py`: render nhãn YOLO lên ảnh; nhận dataset/output bằng
  tham số CLI.
- `qa/`: script QA VMS/report từ môi trường triển khai cũ.

Các script QA cần VMS server, database, browser và file báo cáo ngoài repository;
chúng không thuộc đường chạy inference chính. Không lưu password vào source;
dùng biến môi trường `VMS_TEST_PASSWORD` và điều chỉnh URL/path theo môi trường.

Ví dụ dry-run converter từ root repository:

```powershell
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_yolo `
  --max-images-per-split 10
```

