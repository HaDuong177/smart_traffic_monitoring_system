"""Shared in-memory records and JSON output schemas for the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
import math
from pathlib import Path
from typing import Any, Mapping, TypeAlias


def _clamp_unit(value: float) -> float:
    """Clamp a finite score to ``[0, 1]``; non-finite scores become zero."""

    value = float(value)
    if not math.isfinite(value):
        return 0.0
    return min(1.0, max(0.0, value))


def format_timestamp(seconds: float) -> str:
    """Format relative video seconds as ``HH:MM:SS.mmm``."""

    value = float(seconds)
    if not math.isfinite(value) or value < 0:
        value = 0.0
    total_milliseconds = int(round(value * 1000.0))
    hours, remainder = divmod(total_milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"


def _to_primitive(value: Any) -> Any:
    """Convert nested schema values into values accepted by ``json.dump``."""

    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        return {str(key): _to_primitive(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_primitive(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: _to_primitive(getattr(value, item.name))
            for item in fields(value)
            if item.metadata.get("serialize", True)
        }
    return value


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Axis-aligned ``xyxy`` bounding box in pixels."""

    x1: float
    y1: float
    x2: float
    y2: float
    score: float = 1.0

    @property
    def width(self) -> float:
        return max(0.0, float(self.x2) - float(self.x1))

    @property
    def height(self) -> float:
        return max(0.0, float(self.y2) - float(self.y1))

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center_x(self) -> float:
        return (float(self.x1) + float(self.x2)) / 2.0

    @property
    def center_y(self) -> float:
        return (float(self.y1) + float(self.y2)) / 2.0

    @property
    def center(self) -> tuple[float, float]:
        return self.center_x, self.center_y

    def to_xyxy(self) -> tuple[float, float, float, float]:
        return float(self.x1), float(self.y1), float(self.x2), float(self.y2)

    def to_xywh(self) -> tuple[float, float, float, float]:
        return float(self.x1), float(self.y1), float(self.width), float(self.height)

    def to_list(self) -> list[float]:
        return list(self.to_xyxy())

    def contains_point(self, x: float, y: float) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


BBox: TypeAlias = BoundingBox


@dataclass(frozen=True, slots=True)
class CharacterDetection:
    """One character detector result in plate-crop coordinates."""

    label: str
    confidence: float
    bbox: BoundingBox

    @property
    def character(self) -> str:
        """Compatibility alias for call sites that use OCR terminology."""

        return self.label


@dataclass(frozen=True, slots=True)
class TrackDetection:
    """One tracked object observation in full-frame coordinates."""

    track_id: int
    class_name: str
    confidence: float
    bbox: BoundingBox
    class_id: int = -1
    frame_index: int = 0
    timestamp_seconds: float = 0.0


TrackedObject: TypeAlias = TrackDetection


@dataclass(frozen=True, slots=True)
class PlateDetection:
    """A plate bbox detected inside a tracked vehicle crop."""

    track_id: int
    frame_index: int
    timestamp_seconds: float
    confidence: float
    vehicle_class: str
    vehicle_class_confidence: float
    plate_bbox: BoundingBox
    plate_corners: tuple[tuple[float, float], ...] | None = field(
        default=None,
        repr=False,
        metadata={"serialize": False},
    )


@dataclass(frozen=True, slots=True)
class OCRObservation:
    """Plate OCR evidence associated with one vehicle track and frame."""

    track_id: int
    frame_index: int
    timestamp_seconds: float
    raw_text: str
    normalized_text: str
    plate_confidence: float
    mean_character_confidence: float
    quality_score: float
    vehicle_class: str
    vehicle_class_confidence: float
    plate_bbox: BoundingBox
    valid_format: bool

    @property
    def weight(self) -> float:
        score = (
            0.5 * float(self.plate_confidence)
            + 0.5 * float(self.mean_character_confidence)
        ) * float(self.quality_score)
        return _clamp_unit(score)

    @property
    def text(self) -> str:
        return self.normalized_text

    @property
    def character_confidence(self) -> float:
        return self.mean_character_confidence

    @property
    def crop_quality(self) -> float:
        return self.quality_score


PlateObservation: TypeAlias = OCRObservation


@dataclass(frozen=True, slots=True)
class TrackSpan:
    """Lifetime and winning class metadata for one tracker ID."""

    track_id: int
    start_frame: int
    end_frame: int
    start_seconds: float
    end_seconds: float
    vehicle_class: str
    class_confidence: float
    first_read_frame: int
    best_frame: int


@dataclass(frozen=True, slots=True)
class AppearanceResult:
    """One continuous appearance of a normalized plate in the video."""

    start_frame: int
    end_frame: int
    start_seconds: float
    end_seconds: float
    first_read_frame: int
    best_frame: int
    track_ids: list[int]

    @property
    def start_time(self) -> str:
        return format_timestamp(self.start_seconds)

    @property
    def end_time(self) -> str:
        return format_timestamp(self.end_seconds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "start_seconds": self.start_seconds,
            "end_seconds": self.end_seconds,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "first_read_frame": self.first_read_frame,
            "best_frame": self.best_frame,
            "track_ids": list(self.track_ids),
        }


_CLASS_HEX_COLORS: dict[str, str] = {
    "person": "#3CA0FF",
    "bicycle": "#28C8DC",
    "bus": "#FF50BE",
    "car": "#46DC46",
    "motorcycle": "#FFB414",
    "truck": "#6464FF",
}

@dataclass(frozen=True, slots=True)
class PlateResult:
    """Internal final aggregate for one canonical vehicle identity."""

    id: int
    text: str
    status: str
    confidence: float
    vehicle_class: str
    observation_count: int
    appearances: list[AppearanceResult]
    detections: tuple[TrackDetection, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "status": self.status,
            "confidence": self.confidence,
            "vehicle_class": self.vehicle_class,
            "observation_count": self.observation_count,
            "appearances": [appearance.to_dict() for appearance in self.appearances],
        }

    def to_output_dict(self) -> dict[str, Any]:
        """Return the API-compatible record written to results.json."""
        start_seconds = min(
            (appearance.start_seconds for appearance in self.appearances),
            default=0.0,
        )
        end_seconds = max(
            (appearance.end_seconds for appearance in self.appearances),
            default=start_seconds,
        )

        color = _CLASS_HEX_COLORS.get(self.vehicle_class, "#46DC46")
        note_str = self.text if self.status == "accepted" else ("DETECTED" if self.status == "detected" else "unknown")

        preferred_frames = [
            int(app.best_frame)
            for app in self.appearances
            if int(getattr(app, "best_frame", -1)) >= 0
        ]
        if preferred_frames and self.detections:
            best_det = min(
                self.detections,
                key=lambda d: (
                    min(abs(int(d.frame_index) - f) for f in preferred_frames),
                    -float(d.confidence),
                    int(d.frame_index),
                ),
            )
            detect_time_ms = int(round(float(best_det.timestamp_seconds) * 1000.0))
        elif self.detections:
            best_det = min(
                self.detections,
                key=lambda d: (-float(d.confidence), -float(d.bbox.area), int(d.frame_index)),
            )
            detect_time_ms = int(round(float(best_det.timestamp_seconds) * 1000.0))
        else:
            detect_time_ms = int(round(float(start_seconds) * 1000.0))

        detection_dicts = []
        for det in self.detections:
            detection_dicts.append({
                "time_ms": int(round(float(det.timestamp_seconds) * 1000.0)),
                "conf": round(_clamp_unit(det.confidence), 2),
                "bbox": [round(float(v), 1) for v in det.bbox.to_xyxy()],
            })

        return {
            "object_id": int(self.id),
            "class": str(self.vehicle_class),
            "note": note_str,
            "color": color,
            "start_time_ms": int(round(float(start_seconds) * 1000.0)),
            "detect_time_ms": detect_time_ms,
            "end_time_ms": int(round(float(end_seconds) * 1000.0)),
            "thumbnail": f"uploads/ai_events/{self.id}.jpg",
            "detections": detection_dicts,
        }


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    width: int
    height: int
    fps: float
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return _to_primitive(self)


@dataclass(frozen=True, slots=True)
class ModelMetadata:
    path: str | Path
    sha256: str
    classes: list[str] | tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return _to_primitive(self)


@dataclass(frozen=True, slots=True)
class RunMetadata:
    source_video: str | Path
    annotated_video: str | Path | None
    device: str
    frames_processed: int
    elapsed_seconds: float
    video: VideoMetadata

    def to_dict(self) -> dict[str, Any]:
        return _to_primitive(self)


@dataclass(frozen=True, slots=True)
class RunSummary:
    unique_plates: int
    accepted: int
    uncertain: int

    def to_dict(self) -> dict[str, Any]:
        return _to_primitive(self)


@dataclass(frozen=True, slots=True)
class RunResult:
    """Versioned, JSON-serializable result returned by the public pipeline API."""

    run: RunMetadata
    models: dict[str, ModelMetadata]
    summary: RunSummary
    plates: list[PlateResult]
    schema_version: str = "1.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run": self.run.to_dict(),
            "models": {
                role: metadata.to_dict() for role, metadata in self.models.items()
            },
            "summary": self.summary.to_dict(),
            "plates": [plate.to_dict() for plate in self.plates],
        }

    def to_output_payload(self) -> list[dict[str, Any]]:
        """Return the public JSON payload persisted to results.json."""

        return [plate.to_output_dict() for plate in self.plates]


__all__ = [
    "AppearanceResult",
    "BBox",
    "BoundingBox",
    "CharacterDetection",
    "ModelMetadata",
    "OCRObservation",
    "PlateDetection",
    "PlateObservation",
    "PlateResult",
    "RunMetadata",
    "RunResult",
    "RunSummary",
    "TrackDetection",
    "TrackSpan",
    "TrackedObject",
    "VideoMetadata",
    "format_timestamp",
]
