#!/usr/bin/env python3
"""
Script nhận diện ký tự và đọc biển số xe từ một bức ảnh bất kỳ bằng model vừa train.

Cách dùng:
    python predict_plate.py --image "D:\\plate_char_dataset\\dataset\\images\\test\\20250818_170019_554.jpg"
"""

import argparse
import os
import sys
from pathlib import Path

# Cấu hình cache và temp trên ổ D
os.environ["TEMP"] = r"D:\tmp"
os.environ["TMP"] = r"D:\tmp"
os.environ["TORCH_HOME"] = r"D:\cache\torch"
os.environ["YOLO_CONFIG_DIR"] = r"D:\cache\ultralytics"

from ultralytics import YOLO

def read_license_plate(image_path: str, model_path: str = r"D:\plate_char_dataset\train_runs\yolo11s_plate_char\weights\best.pt", conf_thresh: float = 0.25):
    img_p = Path(image_path)
    if not img_p.is_file():
        print(f"[LỖI] Không tìm thấy file ảnh: {image_path}", file=sys.stderr)
        return

    output_dir = Path(r"D:\plate_char_dataset\test_eval\single_prediction")
    output_dir.mkdir(parents=True, exist_ok=True)

    model = YOLO(model_path)
    results = model.predict(source=str(img_p), conf=conf_thresh, save=True, project=str(output_dir.parent), name=output_dir.name, exist_ok=True)

    boxes = results[0].boxes
    names = model.names

    detections = []
    for i in range(len(boxes)):
        cls_id = int(boxes.cls[i].item())
        conf = float(boxes.conf[i].item())
        xyxy = boxes.xyxy[i].tolist()
        x_center = (xyxy[0] + xyxy[2]) / 2
        y_center = (xyxy[1] + xyxy[3]) / 2
        detections.append({
            "char": names[cls_id],
            "conf": conf,
            "x": x_center,
            "y": y_center,
            "box": xyxy
        })

    # Phân chia 2 dòng biển số dựa trên chiều cao ảnh
    img_h = results[0].orig_shape[0]
    mid_y = img_h / 2

    line1 = sorted([d for d in detections if d["y"] < mid_y], key=lambda d: d["x"])
    line2 = sorted([d for d in detections if d["y"] >= mid_y], key=lambda d: d["x"])

    str_line1 = "".join(d["char"] for d in line1)
    str_line2 = "".join(d["char"] for d in line2)
    full_plate = f"{str_line1} - {str_line2}" if line2 else str_line1

    print("\n" + "=" * 55)
    print(" KẾT QUẢ NHẬN DIỆN BIỂN SỐ XE")
    print("=" * 55)
    print(f"• File ảnh    : {img_p.name}")
    print(f"• Dòng trên   : {str_line1} (độ tin cậy: {[round(d['conf'], 2) for d in line1]})")
    print(f"• Dòng dưới   : {str_line2} (độ tin cậy: {[round(d['conf'], 2) for d in line2]})")
    print(f"👉 BIỂN SỐ    : {full_plate}")
    print("=" * 55)
    print(f"Ảnh kết quả đã vẽ khung lưu tại: {output_dir / img_p.name}\n")

def main():
    parser = argparse.ArgumentParser(description="Đọc biển số xe từ một bức ảnh")
    parser.add_argument("--image", type=str, default=r"D:\plate_char_dataset\dataset\images\test\20250818_170019_554.jpg", help="Đường dẫn file ảnh biển số")
    parser.add_argument("--model", type=str, default=r"D:\plate_char_dataset\train_runs\yolo11s_plate_char\weights\best.pt", help="Đường dẫn file best.pt")
    parser.add_argument("--conf", type=float, default=0.25, help="Ngưỡng confidence (mặc định: 0.25)")
    args = parser.parse_args()

    read_license_plate(args.image, args.model, args.conf)

if __name__ == "__main__":
    main()

