#!/usr/bin/env python3
"""
Script train mô hình nhận diện ký tự biển số (OCR) YOLO11s trên GPU máy cục bộ.
Dataset đã được cấu hình tại: D:\plate_char_dataset\dataset\data.yaml
Kết quả train và checkpoint được lưu tại: D:\plate_char_dataset\train_runs\
"""

import argparse
import os
import sys
from pathlib import Path

# Đảm bảo toàn bộ cache, weights tải về và file tạm được lưu sang ổ D
os.environ["TEMP"] = r"D:\tmp"
os.environ["TMP"] = r"D:\tmp"
os.environ["TORCH_HOME"] = r"D:\cache\torch"
os.environ["YOLO_CONFIG_DIR"] = r"D:\cache\ultralytics"
os.makedirs(r"D:\tmp", exist_ok=True)
os.makedirs(r"D:\cache\torch", exist_ok=True)
os.makedirs(r"D:\cache\ultralytics", exist_ok=True)

import torch
from ultralytics import YOLO

def main():
    parser = argparse.ArgumentParser(description="Huấn luyện mô hình YOLO11s nhận diện ký tự biển số xe")
    parser.add_argument("--data", type=str, default=r"D:\plate_char_dataset\dataset\data.yaml", help="Đường dẫn file data.yaml")
    parser.add_argument("--model", type=str, default="yolo11s.pt", help="Trọng số khởi tạo (mặc định: yolo11s.pt)")
    parser.add_argument("--epochs", type=int, default=50, help="Số epochs huấn luyện (mặc định: 50)")
    parser.add_argument("--batch", type=int, default=8, help="Kích thước batch (khuyên dùng 8 cho RTX 3050 4GB để tránh tràn VRAM)")
    parser.add_argument("--imgsz", type=int, default=640, help="Kích thước ảnh đầu vào (mặc định: 640)")
    parser.add_argument("--device", type=str, default="0", help="Thiết bị tính toán: '0' (GPU) hoặc 'cpu'")
    parser.add_argument("--workers", type=int, default=2, help="Số luồng nạp dữ liệu (dataloader workers)")
    parser.add_argument("--project", type=str, default=r"D:\plate_char_dataset\train_runs", help="Thư mục lưu kết quả train (lưu trên ổ D)")
    parser.add_argument("--name", type=str, default="yolo11s_plate_char", help="Tên phiên train")
    parser.add_argument("--resume", action="store_true", help="Tiếp tục train từ checkpoint cuối")
    args = parser.parse_args()

    data_path = Path(args.data)
    if not data_path.is_file():
        print(f"[LỖI] Không tìm thấy file data.yaml tại: {data_path}", file=sys.stderr)
        sys.exit(1)

    print("=" * 60)
    print(" BẮT ĐẦU HUẤN LUYỆN MÔ HÌNH NHẬN DIỆN KÝ TỰ BIỂN SỐ XE")
    print("=" * 60)
    print(f"- PyTorch Version  : {torch.__version__}")
    print(f"- CUDA Available   : {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"- GPU Thiết bị     : {torch.cuda.get_device_name(0)}")
        print(f"- VRAM khả dụng    : {torch.cuda.get_device_properties(0).total_memory / 1024**3:.2f} GB")
    print(f"- Dataset YAML     : {data_path}")
    print(f"- Model nền        : {args.model}")
    print(f"- Epochs           : {args.epochs}")
    print(f"- Batch Size       : {args.batch}")
    print(f"- Image Size       : {args.imgsz}")
    print(f"- Thư mục lưu run  : {args.project}\\{args.name}")
    print("=" * 60)

    # Nếu đường dẫn model chưa có trên đĩa, ưu tiên lưu vào D:\cache để không chiếm ổ C
    model_target = args.model
    if not os.path.isabs(model_target) and not os.path.exists(model_target):
        model_target = os.path.join(r"D:\cache", args.model)

    # Khởi tạo mô hình
    model = YOLO(model_target)

    # Chạy huấn luyện
    results = model.train(
        data=str(data_path),
        epochs=args.epochs,
        batch=args.batch,
        imgsz=args.imgsz,
        device=args.device,
        workers=args.workers,
        project=args.project,
        name=args.name,
        exist_ok=True,
        pretrained=True,
        amp=True,              # Bật chế độ FP16 tiết kiệm bộ nhớ VRAM
        patience=15,           # Dừng sớm nếu không cải thiện sau 15 epochs
        save=True,
        save_period=10,        # Lưu checkpoint mỗi 10 epochs
        seed=42,
        deterministic=True,
        resume=args.resume
    )

    print("\n" + "=" * 60)
    print(" HUẤN LUYỆN HOÀN TẤT THÀNH CÔNG!")
    print(f"File trọng số tốt nhất (Best weights): {Path(model.trainer.save_dir) / 'weights' / 'best.pt'}")
    print("=" * 60)

if __name__ == "__main__":
    main()
