#!/usr/bin/env python3
"""
Đánh giá mô hình YOLO11s nhận diện ký tự trên tập Test độc lập.
"""

import os
import sys
from pathlib import Path

# Cấu hình cache và temp trên ổ D
os.environ["TEMP"] = r"D:\tmp"
os.environ["TMP"] = r"D:\tmp"
os.environ["TORCH_HOME"] = r"D:\cache\torch"
os.environ["YOLO_CONFIG_DIR"] = r"D:\cache\ultralytics"

import torch
from ultralytics import YOLO

def main():
    model_path = Path(r"D:\plate_char_dataset\train_runs\yolo11s_plate_char\weights\best.pt")
    data_yaml = Path(r"D:\plate_char_dataset\dataset\data.yaml")
    project_dir = r"D:\plate_char_dataset\test_eval"
    run_name = "test_metrics"

    if not model_path.is_file():
        print(f"[LỖI] Không tìm thấy file model: {model_path}", file=sys.stderr)
        sys.exit(1)

    print("=" * 65)
    print(" ĐÁNH GIÁ MÔ HÌNH TRÊN TẬP KIỂM THỬ ĐỘC LẬP (TEST SET)")
    print("=" * 65)
    print(f"- File Model  : {model_path}")
    print(f"- Data YAML   : {data_yaml}")
    print(f"- Device      : GPU 0 ({torch.cuda.get_device_name(0)})")
    print(f"- Thư mục lưu : {project_dir}\\{run_name}")
    print("=" * 65)

    model = YOLO(str(model_path))

    # Chạy đánh giá trên tập test
    metrics = model.val(
        data=str(data_yaml),
        split="test",
        batch=16,
        imgsz=640,
        device=0,
        project=project_dir,
        name=run_name,
        exist_ok=True,
        plots=True,
        save_json=False,
    )

    print("\n" + "=" * 65)
    print(" KẾT QUẢ ĐÁNH GIÁ TRÊN TẬP TEST (TEST SET PERFORMANCE)")
    print("=" * 65)
    print(f"• Precision (P)     : {metrics.box.mp * 100:.2f}%")
    print(f"• Recall (R)        : {metrics.box.mr * 100:.2f}%")
    print(f"• mAP50             : {metrics.box.map50 * 100:.2f}%")
    print(f"• mAP50-95          : {metrics.box.map * 100:.2f}%")
    print(f"• Fitness           : {metrics.fitness:.4f}")
    print("=" * 65)
    print(f"Biểu đồ ma trận nhầm lẫn và kết quả lưu tại: {metrics.save_dir}")

if __name__ == "__main__":
    main()

