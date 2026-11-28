# Pipeline đầy đủ

Đây là bản dùng để chạy thực tế và tích hợp API. Luồng chính gồm phát hiện/
tracking phương tiện, phát hiện biển số OBB hoặc bbox, affine deskew, đọc ký tự
và tổng hợp kết quả qua toàn bộ track.

Khả năng chính:

- Nhận ảnh, video local, HTTP, RTSP hoặc RTMP.
- Prefetch frame và gom crop thành micro-batch.
- Hỗ trợ checkpoint PyTorch `.pt` và TensorRT `.engine`.
- Lưu JSON, profile hiệu năng, crop, ảnh hoặc video annotate.
- Chạy chế độ chỉ phát hiện biển số mà không nạp model OCR.
- Validate contract của model, tracker, file engine và manifest.

Cài từ thư mục gốc repository:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e pipeline
.\.venv\Scripts\python.exe scripts\preflight.py
```

Khuyến nghị dùng `.\scripts\setup.ps1` từ root repository để cài đúng bộ
PyTorch GPU CUDA 12.4 đã pin trong `requirements.txt`.

Chạy ảnh:

```powershell
.\.venv\Scripts\python.exe -m plate_pipeline `
  --image docs\_generated_assets\ai_rewrite_20260907\frame_input_0s186.jpg `
  --output runs\images `
  --config pipeline\configs\default.yaml `
  --device cpu
```

Chạy video:

```powershell
.\.venv\Scripts\python.exe -m plate_pipeline `
  --input samples\demo.mp4 `
  --output runs\full `
  --config pipeline\configs\default.yaml `
  --device 0 `
  --save-crops `
  --save-video
```

Xem toàn bộ tham số:

```powershell
.\.venv\Scripts\python.exe -m plate_pipeline --help
```

Đường dẫn model được resolve theo vị trí YAML. Riêng `model` trong file tracker
BoT-SORT được Ultralytics resolve theo working directory, vì vậy hãy chạy từ
root repository.

Xem hướng dẫn đầy đủ về CLI, config, TensorRT, API và test tại `../README.md`.

