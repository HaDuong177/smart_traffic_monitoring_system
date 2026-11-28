"""Các phép xử lý ảnh: crop xe, affine biển số và sắp xếp ký tự."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Sequence

import cv2
import numpy as np

from .config import Config


VEHICLES = {"car", "bus", "truck", "motorcycle"}
AUTO_PLATE = re.compile(r"^[0-9]{2}[A-Z]{1,2}[0-9]{4,6}$")
MOTO_PLATE = re.compile(r"^[0-9]{2}[A-Z][A-Z0-9][0-9]{4,6}$")


@dataclass(slots=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def height(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self) -> float:
        return self.width * self.height

    def as_list(self) -> list[float]:
        return [self.x1, self.y1, self.x2, self.y2]


@dataclass(slots=True)
class Track:
    id: int
    class_name: str
    confidence: float
    box: Box
    frame: int
    time: float


@dataclass(slots=True)
class Reading:
    track_id: int
    text: str
    confidence: float
    box: Box
    frame: int


def as_list(value: Any) -> list[Any]:
    """Đưa tensor CPU/GPU về list Python để phần sau không phụ thuộc PyTorch."""
    if value is None:
        return []
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    return value.tolist() if hasattr(value, "tolist") else list(value)


def model_names(model: Any) -> dict[int, str]:
    names = model.names
    if isinstance(names, dict):
        return {int(key): str(value) for key, value in names.items()}
    return {index: str(value) for index, value in enumerate(names)}


def crop(image: np.ndarray, box: Box, padding: float = 0.0) -> tuple[np.ndarray, Box]:
    """Nới bbox theo tỉ lệ rồi cắt trong giới hạn ảnh."""
    height, width = image.shape[:2]
    pad_x, pad_y = box.width * padding, box.height * padding
    x1 = max(0, math.floor(box.x1 - pad_x))
    y1 = max(0, math.floor(box.y1 - pad_y))
    x2 = min(width, math.ceil(box.x2 + pad_x))
    y2 = min(height, math.ceil(box.y2 + pad_y))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Bounding box is outside the image")
    used = Box(float(x1), float(y1), float(x2), float(y2))
    return image[y1:y2, x1:x2].copy(), used


def affine_plate(image: np.ndarray, corners: Sequence[Sequence[float]], padding: float) -> np.ndarray:
    """Xoay OBB về biển số nằm ngang bằng affine transform."""
    points = np.asarray(corners, dtype=np.float32)
    if points.shape != (4, 2):
        raise ValueError("OBB must contain four corners")

    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    points = points[np.argsort(angles)]
    points = np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)
    points = center + (points - center) * (1.0 + 2.0 * padding)
    top_left, top_right, bottom_right, bottom_left = points

    width = max(np.linalg.norm(top_right - top_left), np.linalg.norm(bottom_right - bottom_left))
    height = max(np.linalg.norm(bottom_left - top_left), np.linalg.norm(bottom_right - top_right))
    output_size = (max(2, math.ceil(width)), max(2, math.ceil(height)))
    source = np.float32([top_left, top_right, bottom_left])
    target = np.float32([[0, 0], [output_size[0] - 1, 0], [0, output_size[1] - 1]])
    result = cv2.warpAffine(
        image,
        cv2.getAffineTransform(source, target),
        output_size,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    if result.shape[0] > result.shape[1]:
        result = cv2.rotate(result, cv2.ROTATE_90_CLOCKWISE)
    return result


def predict(model: Any, images: list[np.ndarray], settings: dict[str, Any], config: Config) -> list[Any]:
    if not images:
        return []
    results: list[Any] = []
    batch_size = int(settings.get("batch_size", 16))
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    for start in range(0, len(images), batch_size):
        results.extend(
            model.predict(
                source=images[start : start + batch_size],
                imgsz=int(settings.get("imgsz", 320)),
                conf=float(settings.get("conf", 0.25)),
                iou=float(settings.get("iou", 0.5)),
                device=config.device,
                quantize=16 if config.half else None,
                rect=bool(settings.get("rect", False)),
                verbose=False,
            )
        )
    return results


def track_vehicles(model: Any, frame: np.ndarray, frame_id: int, fps: float, config: Config) -> list[Track]:
    results = model.track(
        source=frame,
        persist=True,
        tracker=str(config.tracker),
        imgsz=int(config.object.get("imgsz", 640)),
        conf=float(config.object.get("conf", 0.25)),
        iou=float(config.object.get("iou", 0.7)),
        max_det=int(config.object.get("max_det", 300)),
        device=config.device,
        quantize=16 if config.half else None,
        verbose=False,
    )
    if not results or results[0].boxes is None or results[0].boxes.id is None:
        return []

    boxes = results[0].boxes
    names = model_names(results[0])
    return [
        Track(
            id=int(track_id),
            class_name=names[int(class_id)],
            confidence=float(confidence),
            box=Box(*(float(value) for value in xyxy)),
            frame=frame_id,
            time=frame_id / fps,
        )
        for xyxy, confidence, class_id, track_id in zip(
            as_list(boxes.xyxy), as_list(boxes.conf), as_list(boxes.cls), as_list(boxes.id)
        )
        if names[int(class_id)].lower() in VEHICLES
    ]


def _iou(left: Box, right: Box) -> float:
    width = max(0.0, min(left.x2, right.x2) - max(left.x1, right.x1))
    height = max(0.0, min(left.y2, right.y2) - max(left.y1, right.y1))
    intersection = width * height
    union = left.area + right.area - intersection
    return intersection / union if union else 0.0


def _read_characters(result: Any) -> tuple[str, float]:
    """Bỏ box ký tự trùng, tách một/hai dòng rồi đọc trái sang phải."""
    if result.boxes is None:
        return "", 0.0
    raw_names = result.names
    names = (
        {int(key): str(value) for key, value in raw_names.items()}
        if isinstance(raw_names, dict)
        else {index: str(value) for index, value in enumerate(raw_names)}
    )
    characters = [
        (names[int(class_id)], float(confidence), Box(*(float(value) for value in xyxy)))
        for xyxy, confidence, class_id in zip(
            as_list(result.boxes.xyxy), as_list(result.boxes.conf), as_list(result.boxes.cls)
        )
    ]

    # NMS class-agnostic: các nhãn cùng một vị trí phải cạnh tranh với nhau.
    kept: list[tuple[str, float, Box]] = []
    for item in sorted(characters, key=lambda value: value[1], reverse=True):
        if all(_iou(item[2], other[2]) <= 0.35 for other in kept):
            kept.append(item)
    if not kept:
        return "", 0.0

    center_y = lambda item: (item[2].y1 + item[2].y2) / 2
    by_y = sorted(kept, key=center_y)
    median_height = float(np.median([item[2].height for item in by_y]))
    gaps = [center_y(by_y[i + 1]) - center_y(by_y[i]) for i in range(len(by_y) - 1)]
    if gaps and max(gaps) > 0.6 * median_height:
        split = gaps.index(max(gaps)) + 1
        rows = [by_y[:split], by_y[split:]]
    else:
        rows = [by_y]
    rows = [sorted(row, key=lambda item: item[2].x1) for row in rows]

    # Sửa các cặp dễ nhầm dựa trên vị trí chuẩn của biển Việt Nam.
    to_digit = {"B": "8", "D": "0", "O": "0", "Q": "0", "I": "1", "L": "1", "J": "1", "Z": "2", "E": "3", "A": "4", "S": "5", "G": "6"}
    to_letter = {"0": "D", "2": "Z", "3": "E", "4": "A", "5": "S", "6": "G", "8": "B"}
    labels: list[str] = []
    confidences: list[float] = []
    for row_index, row in enumerate(rows):
        for index, (label, confidence, _) in enumerate(row):
            want_digit = index < 2 or (len(rows) == 2 and row_index == 1) or (len(rows) == 1 and index >= 4)
            want_letter = row_index == 0 and index == 2
            labels.append(to_digit.get(label, label) if want_digit else to_letter.get(label, label) if want_letter else label)
            confidences.append(confidence)
    return "".join(labels), float(np.mean(confidences))


def valid_plate(text: str, vehicle_class: str) -> bool:
    pattern = MOTO_PLATE if vehicle_class == "motorcycle" else AUTO_PLATE
    return pattern.fullmatch(text) is not None


def read_plates(
    frame: np.ndarray,
    tracks: list[Track],
    plate_model: Any,
    character_model: Any,
    config: Config,
) -> list[Reading]:
    """Chạy plate model trên crop xe, sau đó character model trên crop biển."""
    vehicles: list[tuple[Track, np.ndarray, Box]] = []
    for track in tracks:
        try:
            image, used_box = crop(frame, track.box, float(config.plate.get("vehicle_padding", 0.1)))
            vehicles.append((track, image, used_box))
        except ValueError:
            pass
    plate_results = predict(plate_model, [item[1] for item in vehicles], config.plate, config)

    candidates: list[tuple[Track, Box, np.ndarray]] = []
    for (track, vehicle_image, vehicle_box), result in zip(vehicles, plate_results):
        detected: list[tuple[float, Box, Any]] = []
        if result.obb is not None:
            for corners, confidence in zip(as_list(result.obb.xyxyxyxy), as_list(result.obb.conf)):
                xs, ys = [point[0] for point in corners], [point[1] for point in corners]
                detected.append((float(confidence), Box(min(xs), min(ys), max(xs), max(ys)), corners))
        elif result.boxes is not None:
            for xyxy, confidence in zip(as_list(result.boxes.xyxy), as_list(result.boxes.conf)):
                detected.append((float(confidence), Box(*(float(value) for value in xyxy)), None))
        minimum_width = int(config.plate.get("min_width", 24))
        minimum_height = int(config.plate.get("min_height", 8))
        detected = [item for item in detected if item[1].width >= minimum_width and item[1].height >= minimum_height]
        if not detected:
            continue
        _, local_box, corners = max(detected, key=lambda item: item[0])
        try:
            plate_image = (
                affine_plate(vehicle_image, corners, float(config.plate.get("plate_padding", 0.1)))
                if corners is not None
                else crop(vehicle_image, local_box, float(config.plate.get("plate_padding", 0.1)))[0]
            )
        except ValueError:
            continue
        full_box = Box(
            vehicle_box.x1 + local_box.x1,
            vehicle_box.y1 + local_box.y1,
            vehicle_box.x1 + local_box.x2,
            vehicle_box.y1 + local_box.y2,
        )
        candidates.append((track, full_box, plate_image))

    character_results = predict(
        character_model,
        [item[2] for item in candidates],
        config.characters,
        config,
    )
    readings: list[Reading] = []
    for (track, plate_box, _), result in zip(candidates, character_results):
        text, confidence = _read_characters(result)
        if text:
            readings.append(Reading(track.id, text, confidence, plate_box, track.frame))
    return readings


__all__ = ["Box", "Reading", "Track", "affine_plate", "read_plates", "track_vehicles", "valid_plate"]
