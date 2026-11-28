#!/usr/bin/env python3
"""
Script train mô hình nhận diện phương tiện giao thông (Vehicle Detection) YOLO11s 
trên tập dữ liệu Mapillary Vistas (6 lớp: person, bicycle, bus, car, motorcycle, truck).
"""

import argparse
import os
import sys
from pathlib import Path

# Cấu hình đường dẫn cache và temp
os.environ["TORCH_HOME"] = r"D:\cache\torch"
os.environ["YOLO_CONFIG_DIR"] = r"D:\cache\ultralytics"

import torch
from ultralytics import YOLO

def main():
    parser = argparse.ArgumentParser(description="Huấn luyện mô hình YOLO11s nhận diện phương tiện (Mapillary 6 classes)")
    parser.add_argument("--data", type=str, default=r"C:\mapillary_yolo_human_vehicles\mapillary_yolo_human_vehicles\data.yaml", help="Đường dẫn file data.yaml")
    parser.add_argument("--model", type=str, default="yolo11s.pt", help="Mô hình nền (yolo11s.pt hoặc yolo11n.pt)")
    parser.add_argument("--epochs", type=int, default=30, help="Số epochs huấn luyện (mặc định: 30)")
    parser.add_argument("--batch", type=int, default=8, help="Kích thước batch (khuyên dùng 8 cho RTX 3050 4GB)")
    parser.add_argument("--imgsz", type=int, default=640, help="Kích thước ảnh đầu vào (mặc định: 640)")
    parser.add_argument("--device", type=str, default="0", help="Thiết bị: '0' (GPU) hoặc 'cpu'")
    parser.add_argument("--workers", type=int, default=4, help="Số luồng nạp dữ liệu (workers)")
    parser.add_argument("--project", type=str, default=r"C:\vehicle_train_runs", help="Thư mục lưu kết quả train")
    parser.add_argument("--name", type=str, default="yolo11s_mapillary_vehicle", help="Tên phiên train")
    parser.add_argument("--resume", action="store_true", help="Tiếp tục train từ checkpoint cuối")
    args = parser.parse_args()

    data_path = Path(args.data)
    if not data_path.is_file():
        print(f"[LỖI] Không tìm thấy file data.yaml tại: {data_path}", file=sys.stderr)
        sys.exit(1)

    print("=" * 65)
    print(" BẮT ĐẦU HUẤN LUYỆN MÔ HÌNH NHẬN DIỆN PHƯƠNG TIỆN (VEHICLE DETECTION)")
    print("=" * 65)
    print(f"- PyTorch Version  : {torch.__version__}")
    print(f"- CUDA Available   : {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"- GPU Thiết bị     : {torch.cuda.get_device_name(0)}")
        print(f"- VRAM khả dụng    : {torch.cuda.get_device_properties(0).total_memory / 1024**3:.2f} GB")
    print(f"- Dataset YAML     : {data_path}")
    print(f"- Model khởi tạo   : {args.model}")
    print(f"- Số Epochs        : {args.epochs}")
    print(f"- Batch Size       : {args.batch}")
    print(f"- Image Size       : {args.imgsz}")
    print(f"- Thư mục lưu kết quả: {args.project}\\{args.name}")
    print("=" * 65)

    model_target = args.model
    if not os.path.isabs(model_target) and not os.path.exists(model_target):
        model_target = os.path.join(r"D:\cache", args.model)

    # Khởi tạo mô hình
    model = YOLO(model_target)

    # Bắt đầu huấn luyện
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
        amp=True,              # FP16 tối ưu bộ nhớ VRAM GPU
        patience=10,           # Dừng sớm nếu 10 epochs liên tiếp không tăng mAP
        save=True,
        save_period=5,         # Lưu checkpoint sau mỗi 5 epochs
        seed=42,
        deterministic=True,
        resume=args.resume
    )

    print("\n" + "=" * 65)
    print(" HUẤN LUYỆN MÔ HÌNH PHƯƠNG TIỆN HOÀN TẤT THÀNH CÔNG!")
    print(f"File trọng số tốt nhất: {Path(model.trainer.save_dir) / 'weights' / 'best.pt'}")
    print("=" * 65)

if __name__ == "__main__":
    main()

