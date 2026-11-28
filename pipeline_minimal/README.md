# Pipeline minimal

Bản minimal dành để đọc trước khi tìm hiểu pipeline đầy đủ. Nó giữ nguyên luồng
cốt lõi trong ít module:

```text
video -> track phương tiện -> crop xe -> tìm biển -> affine deskew
      -> đọc ký tự -> vote theo track -> results.json
```

- `config.py`: đọc YAML và resolve đường dẫn.
- `vision.py`: các phép xử lý ảnh và gọi model.
- `pipeline.py`: vòng lặp video, state theo track và ghi output.
- `cli.py`: CLI mỏng.

Package minimal và full cùng có module `plate_pipeline`; hãy dùng virtual
environment riêng:

```powershell
py -3.11 -m venv .venv-minimal
.\.venv-minimal\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-minimal\Scripts\python.exe -m pip install -e pipeline_minimal
.\.venv-minimal\Scripts\python.exe scripts\preflight.py --minimal
```

Khuyến nghị dùng `.\scripts\setup.ps1 -Minimal` từ root repository để cài đúng
bộ PyTorch GPU CUDA 12.4 đã pin trong `requirements.txt`.

Chạy:

```powershell
.\.venv-minimal\Scripts\python.exe -m plate_pipeline `
  --input samples\demo.mp4 `
  --output runs\minimal `
  --config pipeline_minimal\configs\default.yaml `
  --device 0 `
  --save-video
```

Các cờ gồm `--input`, `--output`, `--config`, tùy chọn `--device` và
`--save-video`. Luôn chạy từ root repository để model ReID tương đối được tìm
thấy.

Xem phần giải thích chi tiết và bảng CLI tại `../README.md`.

