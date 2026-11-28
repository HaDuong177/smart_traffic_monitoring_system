"""BoT-SORT adapter for portable-camera object tracking."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .models import _tensor_list
from .schemas import BoundingBox, TrackDetection


class TrackerConfigError(ValueError):
    """Raised when tracker YAML violates the v1 BoT-SORT/GMC contract."""


def validate_tracker_config(path: Path | str) -> dict[str, Any]:
    """Validate the portable-camera GMC and ReID tracker contract."""

    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Tracker configuration not found: {config_path}")
    with config_path.open("r", encoding="utf-8") as stream:
        values = yaml.safe_load(stream)
    if not isinstance(values, dict):
        raise TrackerConfigError("Tracker configuration must be a YAML mapping")
    if values.get("tracker_type") != "botsort":
        raise TrackerConfigError("tracker_type must be 'botsort'")
    if not isinstance(values.get("with_reid"), bool):
        raise TrackerConfigError("with_reid must be a boolean (true/false)")
    if values["with_reid"] is not True:
        raise TrackerConfigError("with_reid must be enabled for the portable tracker")
    if values.get("gmc_method") in (None, "none"):
        raise TrackerConfigError("gmc_method must be enabled for portable video")
    for key in ("proximity_thresh", "appearance_thresh"):
        value = values.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TrackerConfigError(
                f"{key} must be present"
            )
        if not 0.0 <= float(value) <= 1.0:
            raise TrackerConfigError(f"{key} must be between 0 and 1")
    model = values.get("model")
    if not isinstance(model, str) or not model.strip():
        raise TrackerConfigError("model must be a non-empty ReID model name or 'auto'")
    return values


class ObjectTracker:
    """Run object YOLO and persistent BoT-SORT state one frame at a time."""

    def __init__(
        self,
        model: Any,
        settings: Any,
        tracker_config: Path,
        *,
        device: str,
        half: bool = False,
    ) -> None:
        self.model = model
        self.settings = settings
        self.tracker_config = Path(tracker_config)
        self.device = device
        self.half = bool(half)
        validate_tracker_config(self.tracker_config)
        self._class_scores: dict[int, dict[str, float]] = defaultdict(
            lambda: defaultdict(float)
        )
        names = getattr(self.model, "names", {})
        if isinstance(names, dict):
            vehicle_ids = [
                idx for idx, name in names.items()
                if str(name).lower() in {"bus", "car", "motorcycle", "truck"}
            ]
        else:
            vehicle_ids = [
                idx for idx, name in enumerate(names)
                if str(name).lower() in {"bus", "car", "motorcycle", "truck"}
            ]
        self._target_classes = vehicle_ids if vehicle_ids else None

    def reset(self) -> None:
        """Reset tracker/GMC state so IDs never leak into another video."""

        predictor = getattr(self.model, "predictor", None)
        for tracker in getattr(predictor, "trackers", ()) or ():
            reset = getattr(tracker, "reset", None)
            if callable(reset):
                reset()
        self._class_scores.clear()

    def update(
        self,
        frame: np.ndarray,
        *,
        frame_index: int,
        timestamp_seconds: float,
    ) -> list[TrackDetection]:
        """Detect and associate all tracked objects in *frame*."""

        results = self.model.track(
            source=frame,
            persist=True,
            tracker=str(self.tracker_config),
            imgsz=int(self.settings.imgsz),
            conf=float(self.settings.conf),
            iou=float(self.settings.iou),
            max_det=int(self.settings.max_det),
            classes=self._target_classes,
            device=self.device,
            quantize=16 if self.half else None,
            verbose=False,
        )
        if not results:
            return []

        result = results[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None or getattr(boxes, "id", None) is None:
            return []

        xyxy_values = _tensor_list(boxes.xyxy)
        confidences = _tensor_list(boxes.conf)
        class_ids = _tensor_list(boxes.cls)
        track_ids = _tensor_list(boxes.id)
        names = getattr(result, "names", getattr(self.model, "names", {}))

        detections: list[TrackDetection] = []
        for xyxy, confidence, class_id_value, track_id_value in zip(
            xyxy_values,
            confidences,
            class_ids,
            track_ids,
            strict=False,
        ):
            class_id = int(class_id_value)
            track_id = int(track_id_value)
            class_name = (
                str(names[class_id])
                if isinstance(names, dict)
                else str(names[class_id])
            )
            confidence_float = float(confidence)
            self._class_scores[track_id][class_name] += confidence_float
            detections.append(
                TrackDetection(
                    track_id=track_id,
                    class_id=class_id,
                    class_name=class_name,
                    confidence=confidence_float,
                    bbox=BoundingBox(*(float(value) for value in xyxy)),
                    frame_index=frame_index,
                    timestamp_seconds=timestamp_seconds,
                )
            )
        return detections

    def stable_class(self, track_id: int) -> tuple[str | None, float]:
        """Return confidence-weighted class vote and its normalized share."""

        scores = self._class_scores.get(track_id)
        if not scores:
            return None, 0.0
        class_name, best_score = max(scores.items(), key=lambda item: (item[1], item[0]))
        total = sum(scores.values())
        return class_name, (best_score / total if total > 0 else 0.0)


__all__ = ["ObjectTracker", "TrackerConfigError", "validate_tracker_config"]
