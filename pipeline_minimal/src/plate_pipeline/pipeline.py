"""Pipeline video tối giản: track xe -> tìm biển -> đọc chữ -> gộp theo track."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any

import cv2

from .config import Config, load_config
from .vision import Reading, Track, read_plates, track_vehicles, valid_plate


COLORS = {
    "car": "#46DC46",
    "bus": "#FF50BE",
    "truck": "#6464FF",
    "motorcycle": "#FFB414",
}


@dataclass(slots=True)
class TrackState:
    class_scores: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    detections: list[Track] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)

    def add(self, track: Track) -> None:
        self.class_scores[track.class_name] += track.confidence
        self.detections.append(track)

    @property
    def class_name(self) -> str:
        return max(self.class_scores, key=self.class_scores.get)


def _load_yolo(path: Path, role: str) -> Any:
    from ultralytics import YOLO

    # TensorRT không lưu task đủ rõ; plate engine phải được báo là OBB.
    task = "obb" if role == "plate" and path.suffix == ".engine" else "detect"
    return YOLO(str(path), task=task) if path.suffix == ".engine" else YOLO(str(path))


def _reset_tracker(model: Any) -> None:
    predictor = getattr(model, "predictor", None)
    for tracker in getattr(predictor, "trackers", ()) or ():
        if hasattr(tracker, "reset"):
            tracker.reset()


def _choose_reading(state: TrackState, threshold: float) -> tuple[str, str, float, int]:
    """Vote theo tổng confidence; ưu tiên chuỗi đúng định dạng biển Việt Nam."""
    groups: dict[str, list[Reading]] = defaultdict(list)
    for reading in state.readings:
        groups[reading.text].append(reading)
    if not groups:
        return "unknown", "unknown", 0.0, -1

    valid = {
        text: items
        for text, items in groups.items()
        if valid_plate(text, state.class_name)
    }
    choices = valid or groups
    text, items = max(
        choices.items(),
        key=lambda pair: (
            sum(item.confidence for item in pair[1]),
            len(pair[1]),
            max(item.confidence for item in pair[1]),
        ),
    )
    confidence = sum(item.confidence for item in items) / len(items)
    accepted = text in valid and confidence >= threshold
    best_frame = max(items, key=lambda item: item.confidence).frame
    return text if accepted else "unknown", "accepted" if accepted else "unknown", confidence, best_frame


def _output_record(track_id: int, state: TrackState, threshold: float) -> dict[str, Any]:
    text, status, confidence, best_frame = _choose_reading(state, threshold)
    first, last = state.detections[0], state.detections[-1]
    best_detection = min(
        state.detections,
        key=lambda item: (
            abs(item.frame - best_frame) if best_frame >= 0 else -item.confidence,
            -item.confidence,
        ),
    )
    return {
        "object_id": track_id,
        "class": state.class_name,
        "note": text,
        "color": COLORS[state.class_name],
        "start_time_ms": round(first.time * 1000),
        "detect_time_ms": round(best_detection.time * 1000),
        "end_time_ms": round(last.time * 1000),
        "thumbnail": f"uploads/ai_events/{track_id}.jpg",
        "detections": [
            {
                "time_ms": round(item.time * 1000),
                "conf": round(item.confidence, 2),
                "bbox": [round(value, 1) for value in item.box.as_list()],
            }
            for item in state.detections
        ],
        # Hai field dưới giúp người học quan sát bước temporal consensus.
        "ocr_status": status,
        "ocr_confidence": round(confidence, 3),
    }


def _draw(frame: Any, tracks: list[Track], readings: list[Reading]) -> Any:
    annotated = frame.copy()
    text_by_track = {item.track_id: item.text for item in readings}
    for track in tracks:
        x1, y1, x2, y2 = map(int, track.box.as_list())
        label = f"{track.id} {track.class_name}"
        if track.id in text_by_track:
            label += f" {text_by_track[track.id]}"
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (70, 220, 70), 2)
        cv2.putText(annotated, label, (x1, max(18, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (70, 220, 70), 2)
    for reading in readings:
        x1, y1, x2, y2 = map(int, reading.box.as_list())
        cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 220, 255), 2)
    return annotated


class VideoPlatePipeline:
    """API duy nhất của bản học. Model được load một lần và tái sử dụng."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.object_model = _load_yolo(config.object_model, "object")
        self.plate_model = _load_yolo(config.plate_model, "plate")
        self.character_model = _load_yolo(config.character_model, "characters")
        self.last_run_directory: Path | None = None

    @classmethod
    def from_yaml(cls, path: str | Path, device: str | None = None) -> "VideoPlatePipeline":
        config = load_config(path)
        if device is not None:
            config.device = device
        return cls(config)

    def run(self, input_video: str | Path, output_root: str | Path, *, save_video: bool = False) -> list[dict[str, Any]]:
        input_path = Path(input_video).expanduser().resolve()
        if not input_path.is_file():
            raise FileNotFoundError(f"Video not found: {input_path}")

        capture = cv2.VideoCapture(str(input_path))
        if not capture.isOpened():
            raise RuntimeError(f"Cannot open video: {input_path}")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if fps <= 0 or width <= 0 or height <= 0:
            capture.release()
            raise RuntimeError("Video has invalid FPS or dimensions")

        output_root = Path(output_root).expanduser().resolve()
        output_root.mkdir(parents=True, exist_ok=True)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
        run_directory = output_root / f"{input_path.stem}_{run_id}"
        run_directory.mkdir()
        writer = None
        if save_video:
            writer = cv2.VideoWriter(
                str(run_directory / "annotated.mp4"),
                cv2.VideoWriter_fourcc(*"mp4v"),
                fps,
                (width, height),
            )
            if not writer.isOpened():
                capture.release()
                raise RuntimeError("Cannot create annotated.mp4")

        states: dict[int, TrackState] = {}
        frame_id = 0
        started = time.perf_counter()
        self.last_run_directory = None
        _reset_tracker(self.object_model)
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                tracks = track_vehicles(self.object_model, frame, frame_id, fps, self.config)
                readings = read_plates(
                    frame,
                    tracks,
                    self.plate_model,
                    self.character_model,
                    self.config,
                )
                for track in tracks:
                    states.setdefault(track.id, TrackState()).add(track)
                for reading in readings:
                    states[reading.track_id].readings.append(reading)
                if writer is not None:
                    writer.write(_draw(frame, tracks, readings))
                frame_id += 1
                if frame_id == 1 or frame_id % 30 == 0:
                    elapsed = time.perf_counter() - started
                    print(f"Frames: {frame_id} | {frame_id / elapsed:.2f} FPS", flush=True)
        finally:
            capture.release()
            if writer is not None:
                writer.release()
            _reset_tracker(self.object_model)

        if frame_id == 0:
            raise RuntimeError("Video has no decodable frames")
        results = [
            _output_record(track_id, state, self.config.min_character_confidence)
            for track_id, state in sorted(states.items())
            if state.detections[-1].time - state.detections[0].time
            >= self.config.min_track_duration_seconds
        ]
        temporary = run_directory / "results.partial.json"
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(results, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(temporary, run_directory / "results.json")
        self.last_run_directory = run_directory
        return results


__all__ = ["VideoPlatePipeline"]
