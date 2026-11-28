from __future__ import annotations

from pathlib import Path
import sys

import cv2
from PIL import Image, ImageDraw, ImageFont


PROJECT = Path(__file__).resolve().parents[1]
ASSETS = PROJECT / "docs" / "_generated_assets" / "ai_rewrite_20260907"
FRAME = ASSETS / "frame_input_000010_243.jpg"
CONFIG = PROJECT / "pipeline" / "configs" / "mapillary.yaml"


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ("DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf")
        if bold
        else ("DejaVuSerif.ttf", "DejaVuSans.ttf")
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def draw_block_diagram() -> None:
    width, height = 1800, 760
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font = _font(44, bold=True)
    box_title = _font(32, bold=True)
    body = _font(27)
    small = _font(24)
    draw.text((width // 2, 34), "PIPELINE NHẬN DIỆN PHƯƠNG TIỆN VÀ BIỂN SỐ", font=title_font, fill="black", anchor="ma")

    boxes = [
        (70, 160, 530, 500, "MODEL 1", "Phát hiện phương tiện", ["Input: frame đầy đủ", "Output: class, confidence,", "bbox phương tiện"]),
        (670, 160, 1130, 500, "MODEL 2", "Phát hiện biển số", ["Input: crop phương tiện", "Output: confidence,", "bbox biển số"]),
        (1270, 160, 1730, 500, "MODEL 3", "Đọc ký tự", ["Input: crop biển số", "Output: ký tự, confidence,", "bbox từng ký tự"]),
    ]
    for x1, y1, x2, y2, tag, name, lines in boxes:
        draw.rounded_rectangle((x1, y1, x2, y2), radius=24, outline="black", width=5, fill="#FAFAFA")
        draw.text(((x1 + x2) // 2, y1 + 46), tag, font=box_title, fill="black", anchor="ma")
        draw.text(((x1 + x2) // 2, y1 + 102), name, font=body, fill="black", anchor="ma")
        for idx, line in enumerate(lines):
            draw.text((x1 + 35, y1 + 178 + idx * 42), line, font=small, fill="black")

    for start_x, end_x, label in ((530, 670, "crop xe"), (1130, 1270, "crop biển")):
        y = 330
        draw.line((start_x + 12, y, end_x - 22, y), fill="black", width=6)
        draw.polygon([(end_x - 22, y - 15), (end_x - 22, y + 15), (end_x, y)], fill="black")
        draw.text(((start_x + end_x) // 2, y - 38), label, font=small, fill="black", anchor="ms")

    draw.line((300, 500, 300, 605), fill="black", width=5)
    draw.line((300, 605, 900, 605), fill="black", width=5)
    draw.polygon([(900, 590), (900, 620), (930, 605)], fill="black")
    draw.text((610, 570), "bbox + class + confidence", font=small, fill="black", anchor="ms")
    draw.rounded_rectangle((930, 545, 1485, 680), radius=18, outline="black", width=4, fill="white")
    draw.text((1208, 573), "BoT-SORT / track_id", font=body, fill="black", anchor="ma")
    draw.text((1208, 620), "gom các lần đọc → voting → results.json", font=small, fill="black", anchor="ma")
    image.save(ASSETS / "so_do_khoi_ba_mo_hinh.png", dpi=(180, 180))


def create_pipeline_stage_images() -> None:
    sys.path.insert(0, str(PROJECT / "pipeline" / "src"))
    from plate_pipeline.config import load_config
    from plate_pipeline.models import YoloModelBundle
    from plate_pipeline.plate_reader import (
        PlateReader,
        assemble_character_text,
        bbox_to_crop,
        crop_with_padding,
    )
    from plate_pipeline.schemas import TrackDetection

    image = cv2.imread(str(FRAME), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(FRAME)
    # FFmpeg's MJPEG output can omit a marker expected by python-docx. Re-encode
    # the exact decoded frame without changing its pixels for Word embedding.
    cv2.imwrite(str(ASSETS / "model1_input_frame.jpg"), image)
    config = load_config(CONFIG)
    models = YoloModelBundle.load(config)
    object_batches = models.predict_objects([image], config.object, device=config.runtime.device)
    tracks = [
        TrackDetection(
            track_id=index,
            class_id=detection.class_id,
            class_name=detection.class_name,
            confidence=detection.confidence,
            bbox=detection.bbox,
        )
        for index, detection in enumerate(object_batches[0], start=1)
    ]
    reader = PlateReader(models, config.plate, config.characters, config.runtime.device)
    plates = reader.detect(image, tracks)
    if not plates:
        raise RuntimeError("No plate was detected in the selected frame")

    all_candidates = []
    for plate in plates:
        track = next(item for item in tracks if item.track_id == plate.track_id)
        plate_crop, _ = crop_with_padding(image, plate.plate_bbox, padding=config.plate.plate_padding)
        char_batches = models.predict_characters([plate_crop], config.characters, device=config.runtime.device)
        raw_text, ordered = assemble_character_text(char_batches[0])
        all_candidates.append((len(ordered), plate.plate_bbox.area, raw_text, track, plate, plate_crop, ordered))
    _, _, raw_text, track, plate, plate_crop, characters = max(all_candidates, key=lambda item: (item[0], item[1]))

    vehicle_crop, used_vehicle_bbox = crop_with_padding(image, track.bbox, padding=config.plate.vehicle_padding)
    vehicle_scale = 3
    vehicle_large = cv2.resize(
        vehicle_crop,
        None,
        fx=vehicle_scale,
        fy=vehicle_scale,
        interpolation=cv2.INTER_CUBIC,
    )
    plate_scale = 8
    plate_large = cv2.resize(
        plate_crop,
        None,
        fx=plate_scale,
        fy=plate_scale,
        interpolation=cv2.INTER_CUBIC,
    )
    cv2.imwrite(str(ASSETS / "model2_input_vehicle_crop.jpg"), vehicle_large)
    cv2.imwrite(str(ASSETS / "model3_input_plate_crop.jpg"), plate_large)

    object_output = image.copy()
    x1, y1, x2, y2 = (int(round(v)) for v in track.bbox.to_xyxy())
    cv2.rectangle(object_output, (x1, y1), (x2, y2), (0, 170, 255), 4)
    label = f"{track.class_name} #{track.track_id} {track.confidence:.2f}"
    cv2.putText(object_output, label, (x1, max(24, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(object_output, label, (x1, max(24, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 170, 255), 2, cv2.LINE_AA)
    cv2.imwrite(str(ASSETS / "model1_output_vehicle_boxes.jpg"), object_output)

    plate_local = bbox_to_crop(plate.plate_bbox, used_vehicle_bbox, clamp=True)
    plate_output = vehicle_large.copy()
    px1, py1, px2, py2 = (int(round(v * vehicle_scale)) for v in plate_local.to_xyxy())
    cv2.rectangle(plate_output, (px1, py1), (px2, py2), (0, 200, 0), 7)
    label = f"plate {plate.confidence:.2f}"
    cv2.putText(plate_output, label, (px1, max(45, py1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.25, (0, 0, 0), 8, cv2.LINE_AA)
    cv2.putText(plate_output, label, (px1, max(45, py1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.25, (0, 200, 0), 3, cv2.LINE_AA)
    cv2.imwrite(str(ASSETS / "model2_output_plate_box.jpg"), plate_output)

    char_output = plate_large.copy()
    for char in characters:
        x1, y1, x2, y2 = (int(round(v * plate_scale)) for v in char.bbox.to_xyxy())
        cv2.rectangle(char_output, (x1, y1), (x2, y2), (0, 170, 255), 4)
        cv2.putText(char_output, char.label, (x1, max(28, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 0, 0), 6, cv2.LINE_AA)
        cv2.putText(char_output, char.label, (x1, max(28, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 170, 255), 2, cv2.LINE_AA)
    cv2.imwrite(str(ASSETS / "model3_output_character_boxes.jpg"), char_output)
    (ASSETS / "visual_example.txt").write_text(
        f"track_id={track.track_id}\nvehicle_class={track.class_name}\n"
        f"vehicle_confidence={track.confidence:.6f}\nplate_confidence={plate.confidence:.6f}\n"
        f"raw_text={raw_text.replace(chr(10), '/')}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    draw_block_diagram()
    create_pipeline_stage_images()
