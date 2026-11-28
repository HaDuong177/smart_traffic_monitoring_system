"""Script to annotate Mapillary Vistas 6-class YOLO dataset by drawing bounding boxes onto original images.
Output is saved to the directory passed with ``--output-dir``.
Preserves existing datasets and handles large resolutions smoothly.
"""

import argparse
import os
import cv2
import yaml
import time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed

# Distinct color palette for 6 Mapillary classes (BGR format)
CLASS_COLORS = {
    0: (0, 220, 255),     # person: Bright Yellow
    1: (220, 220, 0),     # bicycle: Cyan / Teal
    2: (200, 50, 220),    # bus: Magenta / Purple
    3: (70, 220, 70),     # car: Bright Green
    4: (20, 180, 255),    # motorcycle: Amber Orange
    5: (255, 140, 40),    # truck: Royal Blue
}
DEFAULT_COLOR = (0, 255, 255)

def draw_annotations(img, label_path, class_names):
    if not os.path.exists(label_path):
        return img
    
    h_img, w_img = img.shape[:2]
    
    with open(label_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
        
    thickness = max(2, int(round(min(h_img, w_img) / 400)))
    font_scale = max(0.45, min(h_img, w_img) / 950)
    font_thickness = max(1, int(round(font_scale * 1.6)))
    font = cv2.FONT_HERSHEY_SIMPLEX

    for line in lines:
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        try:
            cls_id = int(parts[0])
            cx, cy, w, h = map(float, parts[1:5])
        except ValueError:
            continue
            
        x1 = int(round((cx - w / 2.0) * w_img))
        y1 = int(round((cy - h / 2.0) * h_img))
        x2 = int(round((cx + w / 2.0) * w_img))
        y2 = int(round((cy + h / 2.0) * h_img))
        
        # Clamp to image boundaries
        x1 = max(0, min(w_img - 1, x1))
        y1 = max(0, min(h_img - 1, y1))
        x2 = max(0, min(w_img - 1, x2))
        y2 = max(0, min(h_img - 1, y2))
        
        color = CLASS_COLORS.get(cls_id, DEFAULT_COLOR)
        cls_name = class_names[cls_id] if cls_id < len(class_names) else f"class_{cls_id}"
        
        # Draw bounding box
        cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
        
        # Draw label badge
        (text_w, text_h), baseline = cv2.getTextSize(cls_name, font, font_scale, font_thickness)
        
        badge_y1 = max(0, y1 - text_h - baseline - 4)
        badge_y2 = y1 if y1 - text_h - baseline - 4 >= 0 else y1 + text_h + baseline + 4
        badge_x2 = min(w_img - 1, x1 + text_w + 6)
        
        cv2.rectangle(img, (x1, badge_y1), (badge_x2, badge_y2), color, -1)
        text_y = badge_y2 - baseline - 2 if badge_y1 == y1 else y1 - 3
        if text_y < text_h:
            text_y = badge_y2 - 3
            
        cv2.putText(img, cls_name, (x1 + 3, text_y), font, font_scale, (0, 0, 0), font_thickness, cv2.LINE_AA)
        
    return img

def process_single_image(args):
    img_path, lbl_path, out_path, class_names = args
    try:
        img = cv2.imread(str(img_path))
        if img is None:
            return False
        annotated = draw_annotations(img, str(lbl_path), class_names)
        cv2.imwrite(str(out_path), annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return True
    except Exception:
        return False

def annotate_mapillary(
    dataset_dir: str,
    output_dir: str,
    max_workers: int = 14,
):
    dataset_path = Path(dataset_dir)
    output_path = Path(output_dir)
    
    yaml_path = dataset_path / "data.yaml"
    with open(yaml_path, "r", encoding="utf-8") as f:
        data_cfg = yaml.safe_load(f)
        
    names_raw = data_cfg.get("names", {})
    if isinstance(names_raw, dict):
        class_names = [names_raw[i] for i in sorted(names_raw.keys())]
    else:
        class_names = list(names_raw)
        
    print(f"=== ANNOTATING MAPILLARY 6-CLASS DATASET ===")
    print(f"Source: {dataset_path}")
    print(f"Destination: {output_path}")
    print(f"Classes: {class_names}")
    
    splits = ["val", "train"]
    total_images_all = 0
    for split in splits:
        img_dir = dataset_path / "images" / split
        lbl_dir = dataset_path / "labels" / split
        out_split_dir = output_path / split
        out_split_dir.mkdir(parents=True, exist_ok=True)
        
        if not img_dir.exists():
            continue
            
        img_files = sorted([p for p in img_dir.iterdir() if p.suffix.lower() in [".jpg", ".jpeg", ".png"]])
        tasks = []
        for img_p in img_files:
            lbl_p = lbl_dir / f"{img_p.stem}.txt"
            out_p = out_split_dir / img_p.name
            # Skip if already exists and non-empty
            if out_p.exists() and out_p.stat().st_size > 0:
                continue
            tasks.append((img_p, lbl_p, out_p, class_names))
            
        print(f"\n--- Processing split '{split}': {len(tasks)} images remaining (total: {len(img_files)}) ---")
        if not tasks:
            print(f"Split '{split}' already completed.")
            continue
            
        t0 = time.time()
        done = 0
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(process_single_image, t) for t in tasks]
            for f in as_completed(futures):
                done += 1
                if done % 500 == 0 or done == len(tasks):
                    elapsed = time.time() - t0
                    speed = done / elapsed if elapsed > 0 else 0
                    percent = done / len(tasks) * 100
                    rem = (len(tasks) - done) / speed if speed > 0 else 0
                    print(f"[{split}] {done}/{len(tasks)} ({percent:.1f}%) | Speed: {speed:.1f} img/s | ETA: {rem/60:.1f} min")
                    
        total_time = time.time() - t0
        print(f"[{split}] Done in {total_time:.1f}s ({len(tasks)/total_time:.1f} img/s)")
        total_images_all += len(tasks)
        
    print(f"\nAll finished! Annotated Mapillary dataset ready at:\n  {output_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset_dir")
    parser.add_argument("output_dir")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    annotate_mapillary(args.dataset_dir, args.output_dir, max_workers=args.workers)
