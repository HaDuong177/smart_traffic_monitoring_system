"""Geometry and OCR post-processing helpers for licence-plate crops.

This module deliberately contains no model-loading code.  Callers pass detections
produced by the model adapters in :mod:`plate_pipeline.models`, which keeps every
operation here deterministic and independently testable.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .schemas import (
    BoundingBox,
    CharacterDetection,
    OCRObservation,
    PlateDetection,
    TrackDetection,
)


VIETNAMESE_AUTO_PLATE_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{1,2}[0-9]{4,6}$")
VIETNAMESE_MOTO_PLATE_PATTERN = re.compile(r"^[0-9]{2}[A-Z][A-Z0-9][0-9]{4,6}$")
VIETNAMESE_PLATE_PATTERN = re.compile(r"^[0-9]{2}[A-Z][A-Z0-9]?[0-9]{4,6}$")
PLATE_VEHICLE_CLASSES = frozenset({"bus", "car", "motorcycle", "truck"})


def _character_text(detection: CharacterDetection) -> str:
    """Read the canonical schema field while tolerating the legacy alias."""

    character = getattr(detection, "character", None)
    if character is None:
        character = getattr(detection, "label")
    return str(character)


def _validate_frame_size(frame_width: int, frame_height: int) -> None:
    if frame_width <= 0 or frame_height <= 0:
        raise ValueError("frame_width and frame_height must be positive")


def _validate_padding(padding: float) -> None:
    if not math.isfinite(padding) or padding < 0:
        raise ValueError("padding must be a finite, non-negative fraction")


def clamp_bbox(
    bbox: BoundingBox,
    frame_width: int,
    frame_height: int,
) -> BoundingBox:
    """Clamp a bounding box to image bounds while preserving its score.

    Coordinates follow the usual half-open image convention: ``x2`` may equal
    ``frame_width`` and ``y2`` may equal ``frame_height``.
    """

    _validate_frame_size(frame_width, frame_height)
    x1 = min(max(float(bbox.x1), 0.0), float(frame_width))
    y1 = min(max(float(bbox.y1), 0.0), float(frame_height))
    x2 = min(max(float(bbox.x2), 0.0), float(frame_width))
    y2 = min(max(float(bbox.y2), 0.0), float(frame_height))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("bounding box does not intersect the frame")
    return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2, score=bbox.score)


def padded_bbox(
    bbox: BoundingBox,
    padding: float,
    frame_width: int,
    frame_height: int,
) -> BoundingBox:
    """Expand ``bbox`` by a fraction of its size and clamp to the frame.

    Pixel boundaries are rounded outwards so that the crop never loses a
    partially covered edge pixel.
    """

    _validate_padding(padding)
    _validate_frame_size(frame_width, frame_height)
    if bbox.width <= 0 or bbox.height <= 0:
        raise ValueError("bounding box must have positive width and height")

    pad_x = bbox.width * padding
    pad_y = bbox.height * padding
    expanded = BoundingBox(
        x1=math.floor(bbox.x1 - pad_x),
        y1=math.floor(bbox.y1 - pad_y),
        x2=math.ceil(bbox.x2 + pad_x),
        y2=math.ceil(bbox.y2 + pad_y),
        score=bbox.score,
    )
    return clamp_bbox(expanded, frame_width, frame_height)


def crop_with_padding(
    image: np.ndarray,
    bbox: BoundingBox,
    padding: float = 0.0,
) -> tuple[np.ndarray, BoundingBox]:
    """Return a copied crop and the exact full-frame box used for slicing."""

    if not isinstance(image, np.ndarray) or image.ndim < 2:
        raise ValueError("image must be a NumPy array with at least two dimensions")
    frame_height, frame_width = image.shape[:2]
    crop_bbox = padded_bbox(bbox, padding, frame_width, frame_height)

    # padded_bbox has already rounded expanded coordinates outwards.  A bbox
    # with zero padding can still be fractional, so round outwards here too.
    x1 = max(0, int(math.floor(crop_bbox.x1)))
    y1 = max(0, int(math.floor(crop_bbox.y1)))
    x2 = min(frame_width, int(math.ceil(crop_bbox.x2)))
    y2 = min(frame_height, int(math.ceil(crop_bbox.y2)))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("bounding box produces an empty crop")

    exact_bbox = BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2, score=bbox.score)
    return image[y1:y2, x1:x2].copy(), exact_bbox


def bbox_to_full_frame(
    local_bbox: BoundingBox,
    crop_bbox: BoundingBox,
    *,
    frame_width: int | None = None,
    frame_height: int | None = None,
) -> BoundingBox:
    """Translate a crop-local bounding box into full-frame coordinates.

    Supplying both frame dimensions additionally clamps the translated box.
    """

    if (frame_width is None) != (frame_height is None):
        raise ValueError("frame_width and frame_height must be supplied together")
    translated = BoundingBox(
        x1=crop_bbox.x1 + local_bbox.x1,
        y1=crop_bbox.y1 + local_bbox.y1,
        x2=crop_bbox.x1 + local_bbox.x2,
        y2=crop_bbox.y1 + local_bbox.y2,
        score=local_bbox.score,
    )
    if frame_width is not None and frame_height is not None:
        return clamp_bbox(translated, frame_width, frame_height)
    return translated


def bbox_to_crop(
    full_bbox: BoundingBox,
    crop_bbox: BoundingBox,
    *,
    clamp: bool = False,
) -> BoundingBox:
    """Translate a full-frame bounding box into coordinates of ``crop_bbox``."""

    translated = BoundingBox(
        x1=full_bbox.x1 - crop_bbox.x1,
        y1=full_bbox.y1 - crop_bbox.y1,
        x2=full_bbox.x2 - crop_bbox.x1,
        y2=full_bbox.y2 - crop_bbox.y1,
        score=full_bbox.score,
    )
    if clamp:
        return clamp_bbox(
            translated,
            int(math.ceil(crop_bbox.width)),
            int(math.ceil(crop_bbox.height)),
        )
    return translated


def corners_to_full_frame(
    corners: Sequence[Sequence[float]],
    crop_bbox: BoundingBox,
) -> tuple[tuple[float, float], ...]:
    """Translate four crop-local OBB corners into full-frame coordinates."""

    if len(corners) != 4:
        raise ValueError("plate OBB must contain exactly four corners")
    translated: list[tuple[float, float]] = []
    for point in corners:
        if len(point) != 2:
            raise ValueError("each plate OBB corner must contain x and y")
        x = float(point[0]) + crop_bbox.x1
        y = float(point[1]) + crop_bbox.y1
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("plate OBB corners must be finite")
        translated.append((x, y))
    return tuple(translated)


def _ordered_quad(corners: Sequence[Sequence[float]]) -> np.ndarray:
    """Return quadrilateral points in top-left clockwise reading order."""

    points = np.asarray(corners, dtype=np.float32)
    if points.shape != (4, 2) or not np.isfinite(points).all():
        raise ValueError("plate OBB must be a finite 4x2 quadrilateral")
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    ordered = points[np.argsort(angles)]
    top_left = int(np.argmin(ordered.sum(axis=1)))
    ordered = np.roll(ordered, -top_left, axis=0)
    if abs(float(cv2.contourArea(ordered))) <= 1.0:
        raise ValueError("plate OBB is degenerate")
    return ordered


def rectify_plate_crop(
    image: np.ndarray,
    corners: Sequence[Sequence[float]],
    padding: float = 0.0,
) -> np.ndarray:
    """Deskew an OBB plate crop using affine transform while preserving aspect ratio.

    OBB output is a rotated rectangle. An affine transform preserves parallelism
    and aspect ratio without artificial keystone/perspective distortion, rendering
    directly to the target crop dimension for optimal throughput.
    """

    if not isinstance(image, np.ndarray) or image.ndim not in (2, 3):
        raise ValueError("image must be a two- or three-dimensional NumPy array")
    if image.size == 0:
        raise ValueError("image must not be empty")
    _validate_padding(padding)

    ordered = _ordered_quad(corners)
    center = ordered.mean(axis=0)
    expanded = center + (ordered - center) * (1.0 + 2.0 * padding)
    top_left, top_right, bottom_right, bottom_left = expanded
    width = max(
        float(np.linalg.norm(top_right - top_left)),
        float(np.linalg.norm(bottom_right - bottom_left)),
    )
    height = max(
        float(np.linalg.norm(bottom_left - top_left)),
        float(np.linalg.norm(bottom_right - top_right)),
    )
    output_width = max(2, int(math.ceil(width)))
    output_height = max(2, int(math.ceil(height)))
    src_pts = np.asarray([top_left, top_right, bottom_left], dtype=np.float32)
    destination = np.asarray(
        [
            [0.0, 0.0],
            [output_width - 1.0, 0.0],
            [0.0, output_height - 1.0],
        ],
        dtype=np.float32,
    )
    transform = cv2.getAffineTransform(src_pts, destination)
    crop = cv2.warpAffine(
        image,
        transform,
        (output_width, output_height),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    if crop.shape[0] > crop.shape[1]:
        crop = cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)
    return np.ascontiguousarray(crop)


def bbox_iou(left: BoundingBox, right: BoundingBox) -> float:
    """Calculate intersection-over-union for two boxes."""

    intersection_width = max(0.0, min(left.x2, right.x2) - max(left.x1, right.x1))
    intersection_height = max(0.0, min(left.y2, right.y2) - max(left.y1, right.y1))
    intersection = intersection_width * intersection_height
    union = left.area + right.area - intersection
    return intersection / union if union > 0 else 0.0


def suppress_overlapping_characters(
    detections: Sequence[CharacterDetection],
    iou_threshold: float = 0.7,
) -> list[CharacterDetection]:
    """Apply class-agnostic NMS and retain the highest-confidence character.

    Class-agnostic suppression is intentional: two different labels predicted at
    the same location are competing readings of one physical character.
    Returned detections retain their original relative order.
    """

    if not 0 <= iou_threshold <= 1:
        raise ValueError("iou_threshold must be between 0 and 1")
    indexed = list(enumerate(detections))
    ranked = sorted(indexed, key=lambda item: (-item[1].confidence, item[0]))
    kept: list[tuple[int, CharacterDetection]] = []
    for original_index, candidate in ranked:
        if all(
            bbox_iou(candidate.bbox, existing.bbox) <= iou_threshold
            for _, existing in kept
        ):
            kept.append((original_index, candidate))
    return [detection for _, detection in sorted(kept, key=lambda item: item[0])]


def cluster_character_rows(
    detections: Sequence[CharacterDetection],
    row_gap_ratio: float = 0.6,
) -> list[list[CharacterDetection]]:
    """Arrange detections into one or two top-to-bottom character rows.

    The largest gap between adjacent y-centres creates a second row only when it
    exceeds ``row_gap_ratio * median_character_height``.  Each row is sorted by
    x-centre.  At most two rows are returned even for noisy detections.
    """

    if not math.isfinite(row_gap_ratio) or row_gap_ratio < 0:
        raise ValueError("row_gap_ratio must be finite and non-negative")
    if not detections:
        return []

    heights = [detection.bbox.height for detection in detections]
    if any(
        height <= 0 or detection.bbox.width <= 0
        for height, detection in zip(heights, detections, strict=True)
    ):
        raise ValueError("character boxes must have positive width and height")
    median_height = float(np.median(np.asarray(heights, dtype=np.float64)))
    by_y = sorted(
        detections,
        key=lambda detection: (detection.bbox.center_y, detection.bbox.center_x),
    )
    if len(by_y) == 1:
        return [by_y]

    gaps = [
        by_y[index + 1].bbox.center_y - by_y[index].bbox.center_y
        for index in range(len(by_y) - 1)
    ]
    split_after = max(range(len(gaps)), key=gaps.__getitem__)
    should_split = gaps[split_after] > row_gap_ratio * median_height
    raw_rows = (
        [by_y[: split_after + 1], by_y[split_after + 1 :]]
        if should_split
        else [by_y]
    )
    return [
        sorted(
            row,
            key=lambda detection: (detection.bbox.center_x, detection.bbox.center_y),
        )
        for row in raw_rows
    ]


def order_character_detections(
    detections: Sequence[CharacterDetection],
    row_gap_ratio: float = 0.6,
) -> list[CharacterDetection]:
    """Flatten OCR detections in reading order (top row, then bottom row)."""

    return [
        detection
        for row in cluster_character_rows(detections, row_gap_ratio=row_gap_ratio)
        for detection in row
    ]


def _expected_syntax_slot(
    row_index: int,
    char_index: int,
    total_rows: int,
    total_chars_in_row: int,
) -> str:
    """Return expected character type ('D' for digit, 'L' for letter, '*' for any).

    Follows the nationwide Vietnamese License Plate Template:
    - 2-row plates: Row 1 is [Digit][Digit] [Letter][Digit/Letter]; Row 2 is 100% [Digits].
    - 1-row plates: [Digit][Digit] [Letter][Letter?] [Digits...].
    """

    if total_rows == 2:
        if row_index == 0:
            if char_index in (0, 1):
                return "D"  # Province code is always 2 digits
            elif char_index == 2:
                return "L"  # Vehicle series is always a letter
            else:
                return "*"  # Secondary series character can be digit or letter
        else:
            return "D"  # Bottom row is always 100% digits
    else:
        if char_index in (0, 1):
            return "D"
        elif char_index == 2:
            return "L"
        elif char_index >= 4:
            return "D"
        else:
            return "*"


def suppress_horizontal_overlapping_characters(
    detections: Sequence[CharacterDetection],
    *,
    iou_threshold: float = 0.35,
    center_distance_ratio: float = 0.45,
    row_gap_ratio: float = 0.6,
) -> list[list[CharacterDetection]]:
    """Cluster characters into rows and suppress each complete overlap group.

    Overlap is evaluated as a graph rather than as disjoint adjacent pairs.  All
    mutually connected hypotheses for one physical glyph therefore compete in
    the same group, including chains of three or more boxes.  Vietnamese plate
    syntax is used only as a tie-breaking preference inside a group.
    """

    if not 0 <= iou_threshold <= 1:
        raise ValueError("iou_threshold must be between 0 and 1")
    if not math.isfinite(center_distance_ratio) or center_distance_ratio < 0:
        raise ValueError("center_distance_ratio must be finite and non-negative")

    rows = cluster_character_rows(detections, row_gap_ratio=row_gap_ratio)
    cleaned_rows: list[list[CharacterDetection]] = []
    for r_idx, row in enumerate(rows):
        sorted_row = sorted(row, key=lambda c: (c.bbox.center_x, c.bbox.center_y))
        if not sorted_row:
            cleaned_rows.append([])
            continue

        def conflicts(left: CharacterDetection, right: CharacterDetection) -> bool:
            dx = abs(right.bbox.center_x - left.bbox.center_x)
            mean_width = (left.bbox.width + right.bbox.width) / 2.0
            return (
                bbox_iou(left.bbox, right.bbox) > iou_threshold
                or dx < center_distance_ratio * mean_width
            )

        # Connected components ensure A/B/C hypotheses at one position are
        # handled together even when A does not directly overlap C.
        remaining = set(range(len(sorted_row)))
        groups: list[list[CharacterDetection]] = []
        while remaining:
            seed = min(remaining)
            remaining.remove(seed)
            component = {seed}
            frontier = [seed]
            while frontier:
                current = frontier.pop()
                neighbours = [
                    index
                    for index in sorted(remaining)
                    if conflicts(sorted_row[current], sorted_row[index])
                ]
                for index in neighbours:
                    remaining.remove(index)
                    component.add(index)
                    frontier.append(index)
            groups.append([sorted_row[index] for index in sorted(component)])

        groups.sort(key=lambda group: min(item.bbox.center_x for item in group))
        new_row: list[CharacterDetection] = []
        for char_pos, group in enumerate(groups):
            expected_type = _expected_syntax_slot(
                r_idx, char_pos, len(rows), len(groups)
            )

            def candidate_key(candidate: CharacterDetection) -> tuple[int, float, float, str]:
                label = _character_text(candidate)
                syntax_match = (
                    expected_type == "*"
                    or (expected_type == "D" and label.isdigit())
                    or (expected_type == "L" and label.isalpha())
                )
                # A very weak syntax-compatible guess must not beat a much
                # stronger generic hypothesis.
                preferred = int(syntax_match and candidate.confidence >= 0.25)
                return (
                    preferred,
                    candidate.confidence,
                    -candidate.bbox.area,
                    label,
                )

            new_row.append(max(group, key=candidate_key))
        cleaned_rows.append(new_row)
    return cleaned_rows


VISUAL_CONFUSION_TO_LETTER: dict[str, str] = {
    "0": "D",
    "2": "Z",
    "3": "E",
    "4": "A",
    "5": "S",
    "6": "G",
    "8": "B",
}

VISUAL_CONFUSION_TO_DIGIT: dict[str, str] = {
    "B": "8",
    "D": "0",
    "O": "0",
    "Q": "0",
    "I": "1",
    "L": "1",
    "J": "1",
    "Z": "2",
    "E": "3",
    "A": "4",
    "S": "5",
    "G": "6",
}


def _format_character_slot(
    char: CharacterDetection,
    expected_type: str,
) -> CharacterDetection:
    lbl = _character_text(char)
    if expected_type == "D" and not lbl.isdigit():
        new_lbl = VISUAL_CONFUSION_TO_DIGIT.get(lbl, lbl)
        if new_lbl != lbl:
            return CharacterDetection(label=new_lbl, confidence=char.confidence, bbox=char.bbox)
    elif expected_type == "L" and not lbl.isalpha():
        new_lbl = VISUAL_CONFUSION_TO_LETTER.get(lbl, lbl)
        if new_lbl != lbl:
            return CharacterDetection(label=new_lbl, confidence=char.confidence, bbox=char.bbox)
    return char


def assemble_character_text(
    detections: Sequence[CharacterDetection],
    *,
    overlap_iou_threshold: float = 0.35,
    center_distance_ratio: float = 0.45,
    row_gap_ratio: float = 0.6,
) -> tuple[str, list[CharacterDetection]]:
    """Suppress duplicate character boxes and assemble raw OCR text in visual reading order.

    Enforces the nationwide Vietnamese License Plate Template across all characters.
    """

    rows = suppress_horizontal_overlapping_characters(
        detections,
        iou_threshold=overlap_iou_threshold,
        center_distance_ratio=center_distance_ratio,
        row_gap_ratio=row_gap_ratio,
    )
    formatted_rows: list[list[CharacterDetection]] = []
    for r_idx, row in enumerate(rows):
        formatted_row: list[CharacterDetection] = []
        for c_idx, char in enumerate(row):
            expected = _expected_syntax_slot(r_idx, c_idx, len(rows), len(row))
            formatted_row.append(_format_character_slot(char, expected))
        formatted_rows.append(formatted_row)

    raw_text = "\n".join(
        "".join(_character_text(character) for character in row) for row in formatted_rows
    )
    ordered = [character for row in formatted_rows for character in row]
    return raw_text, ordered


def normalize_plate_text(text: str) -> str:
    """Uppercase plate text and remove whitespace or visual separators.

    This function deliberately performs no ambiguous-character correction such
    as ``O -> 0`` or ``I -> 1``.
    """

    return re.sub(r"[^A-Z0-9]", "", text.upper())


def is_valid_vietnamese_plate(text: str, vehicle_class: str | None = None) -> bool:
    """Return whether normalized text matches the project's VN pattern."""

    normalized = normalize_plate_text(text)
    if vehicle_class in {"car", "bus", "truck"}:
        return VIETNAMESE_AUTO_PLATE_PATTERN.fullmatch(normalized) is not None
    if vehicle_class == "motorcycle":
        return VIETNAMESE_MOTO_PLATE_PATTERN.fullmatch(normalized) is not None
    return VIETNAMESE_PLATE_PATTERN.fullmatch(normalized) is not None


def mean_character_confidence(detections: Sequence[CharacterDetection]) -> float:
    """Return mean character confidence, or zero for no detections."""

    if not detections:
        return 0.0
    return float(np.mean([detection.confidence for detection in detections]))


def calculate_crop_quality(
    crop: np.ndarray,
    *,
    min_width: int = 24,
    min_height: int = 8,
    sharpness_target: float = 100.0,
) -> float:
    """Estimate crop usability from resolution and Laplacian sharpness.

    The result is clamped to ``[0, 1]``.  A crop reaches full size score at the
    configured plate minimum and full sharpness score at ``sharpness_target``.
    Uniform or completely blurred crops therefore receive zero quality.
    """

    if min_width <= 0 or min_height <= 0:
        raise ValueError("minimum crop dimensions must be positive")
    if not math.isfinite(sharpness_target) or sharpness_target <= 0:
        raise ValueError("sharpness_target must be finite and positive")
    if not isinstance(crop, np.ndarray) or crop.ndim < 2 or crop.size == 0:
        return 0.0

    height, width = crop.shape[:2]
    if height <= 0 or width <= 0:
        return 0.0
    size_score = min(1.0, width / min_width) * min(1.0, height / min_height)

    if crop.ndim == 2:
        gray = crop
    elif crop.shape[2] == 1:
        gray = crop[..., 0]
    else:
        gray = cv2.cvtColor(crop[..., :3], cv2.COLOR_BGR2GRAY)
    gray = np.asarray(gray, dtype=np.uint8)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness_score = min(1.0, max(0.0, sharpness / sharpness_target))
    return float(min(1.0, max(0.0, size_score * sharpness_score)))


def create_ocr_observation(
    track: TrackDetection,
    plate_bbox: BoundingBox,
    plate_confidence: float,
    characters: Sequence[CharacterDetection],
    plate_crop: np.ndarray,
    *,
    min_width: int = 24,
    min_height: int = 8,
    sharpness_target: float = 100.0,
    overlap_iou_threshold: float = 0.35,
    row_gap_ratio: float = 0.6,
) -> OCRObservation | None:
    """Build one normalized OCR observation for temporal aggregation.

    ``None`` is returned when duplicate suppression leaves no characters.  Plate
    and character model confidences are kept separate because
    :class:`OCRObservation` owns the final weighted-score formula.
    """

    if not 0 <= plate_confidence <= 1:
        raise ValueError("plate_confidence must be between 0 and 1")
    raw_text, ordered = assemble_character_text(
        characters,
        overlap_iou_threshold=overlap_iou_threshold,
        row_gap_ratio=row_gap_ratio,
    )
    if not ordered:
        return None

    normalized_text = normalize_plate_text(raw_text)
    return OCRObservation(
        track_id=track.track_id,
        frame_index=track.frame_index,
        timestamp_seconds=track.timestamp_seconds,
        raw_text=raw_text,
        normalized_text=normalized_text,
        plate_confidence=float(plate_confidence),
        mean_character_confidence=mean_character_confidence(ordered),
        quality_score=calculate_crop_quality(
            plate_crop,
            min_width=min_width,
            min_height=min_height,
            sharpness_target=sharpness_target,
        ),
        vehicle_class=track.class_name,
        vehicle_class_confidence=track.confidence,
        plate_bbox=plate_bbox,
        valid_format=is_valid_vietnamese_plate(
            normalized_text, vehicle_class=track.class_name
        ),
    )


def is_plate_position_valid_for_vehicle(
    plate_bbox: BoundingBox,
    track: TrackDetection,
) -> bool:
    """Return whether a plate detection is vertically plausible within the vehicle body.

    Prevents background vehicle plates located in the upper crop corners from
    being associated with foreground vehicles.
    """

    veh_h = track.bbox.height
    if veh_h <= 0:
        return False
    rel_y = (plate_bbox.center_y - track.bbox.y1) / veh_h
    if track.class_name == "motorcycle":
        return rel_y >= 0.35
    return rel_y >= 0.30


def select_containing_track(
    plate_bbox: BoundingBox,
    tracks: Sequence[TrackDetection],
) -> TrackDetection | None:
    """Choose the most appropriate vehicle whose box contains the plate centre.

    Uses geometric vehicle-plate compatibility, relative vertical plausibility,
    and center distance:
    1. Filters candidate vehicles whose bounding boxes contain the plate center
       and where the plate is physically located in the lower vehicle body.
    2. Aspect ratio contributes a finite class-compatibility penalty. It never
       removes an otherwise valid candidate, so unusual/custom plates still
       have a geometric fallback.
    3. Scores candidates by normalized distance, enclosure size, class
       compatibility and detector confidence.
    """

    centre_x, centre_y = plate_bbox.center
    containing = [
        track
        for track in tracks
        if track.class_name in PLATE_VEHICLE_CLASSES
        and track.bbox.contains_point(centre_x, centre_y)
        and is_plate_position_valid_for_vehicle(plate_bbox, track)
    ]
    if not containing:
        return None

    ar = plate_bbox.width / plate_bbox.height if plate_bbox.height > 0 else 1.0

    def _score(track: TrackDetection) -> tuple[float, int]:
        diagonal = max(math.hypot(track.bbox.width, track.bbox.height), 1e-6)
        normalized_distance = math.hypot(
            centre_x - track.bbox.center_x,
            centre_y - track.bbox.center_y,
        ) / diagonal
        enclosure_ratio = max(track.bbox.area / max(plate_bbox.area, 1e-6), 1.0)
        enclosure_penalty = 0.20 * math.log(enclosure_ratio)

        compatibility_penalty = 0.0
        if ar >= 1.7 and track.class_name == "motorcycle":
            compatibility_penalty = 0.35
        elif ar < 1.5 and track.class_name != "motorcycle":
            compatibility_penalty = 0.20

        score = (
            normalized_distance
            + enclosure_penalty
            + compatibility_penalty
            - 0.05 * track.confidence
        )
        return score, track.track_id

    return min(containing, key=_score)


@dataclass(frozen=True, slots=True)
class _VehicleCrop:
    track: TrackDetection
    image: np.ndarray
    bbox: BoundingBox


@dataclass(frozen=True, slots=True)
class _PlateCandidate:
    bbox: BoundingBox
    confidence: float
    source_track: TrackDetection
    corners: tuple[tuple[float, float], ...] | None = None


@dataclass(frozen=True, slots=True)
class _AssignedPlate:
    bbox: BoundingBox
    confidence: float
    track: TrackDetection
    corners: tuple[tuple[float, float], ...] | None = None


def _deduplicate_plate_candidates(
    candidates: Sequence[_PlateCandidate],
    *,
    iou_threshold: float = 0.5,
) -> list[_PlateCandidate]:
    """Class-agnostic NMS for the same plate found in overlapping vehicle crops."""

    if not 0 <= iou_threshold <= 1:
        raise ValueError("iou_threshold must be between 0 and 1")
    ranked = sorted(
        candidates,
        key=lambda candidate: (
            -candidate.confidence,
            candidate.bbox.x1,
            candidate.bbox.y1,
            candidate.source_track.track_id,
        ),
    )
    kept: list[_PlateCandidate] = []
    for candidate in ranked:
        if all(
            bbox_iou(candidate.bbox, existing.bbox) <= iou_threshold
            for existing in kept
        ):
            kept.append(candidate)
    return kept


class PlateReader:
    """Batch plate detection and OCR across one or more video frames."""

    def __init__(
        self,
        models: Any,
        plate_settings: Any,
        character_settings: Any,
        device: str,
    ) -> None:
        self.models = models
        self.plate_settings = plate_settings
        self.character_settings = character_settings
        self.device = device

    def detect(
        self,
        frame: np.ndarray,
        tracks: Sequence[TrackDetection],
        *,
        on_vehicle_crop: Callable[[TrackDetection, np.ndarray], None] | None = None,
        on_plate_crop: Callable[[PlateDetection, np.ndarray], None] | None = None,
    ) -> list[PlateDetection]:
        """Compatibility wrapper for detecting plates in one frame."""

        return self.detect_many(
            [frame],
            [tracks],
            on_vehicle_crop=on_vehicle_crop,
            on_plate_crop=on_plate_crop,
        )[0]

    def detect_many(
        self,
        frames: Sequence[np.ndarray],
        tracks_by_frame: Sequence[Sequence[TrackDetection]],
        *,
        on_vehicle_crop: Callable[[TrackDetection, np.ndarray], None] | None = None,
        on_plate_crop: Callable[[PlateDetection, np.ndarray], None] | None = None,
    ) -> list[list[PlateDetection]]:
        """Detect plates with one model batch while keeping frame-local assignment."""

        frame_list = list(frames)
        track_batches = [list(tracks) for tracks in tracks_by_frame]
        if len(frame_list) != len(track_batches):
            raise ValueError("frames and tracks_by_frame must have the same length")
        results_by_frame: list[list[PlateDetection]] = [
            [] for _ in frame_list
        ]
        if not frame_list:
            return results_by_frame

        scan_every = int(getattr(self.plate_settings, "scan_every_n_frames", 1))
        if scan_every <= 0:
            raise ValueError("scan_every_n_frames must be positive")
        vehicle_padding = float(getattr(self.plate_settings, "vehicle_padding", 0.1))
        eligible_by_frame: list[list[TrackDetection]] = []
        indexed_vehicle_crops: list[tuple[int, _VehicleCrop]] = []

        for frame_slot, (frame, tracks) in enumerate(
            zip(frame_list, track_batches, strict=True)
        ):
            if not isinstance(frame, np.ndarray) or frame.ndim not in (2, 3):
                raise ValueError(
                    "frame must be a two- or three-dimensional NumPy array"
                )
            eligible = [
                track
                for track in tracks
                if track.class_name in PLATE_VEHICLE_CLASSES
                and track.frame_index % scan_every == 0
            ]
            eligible_by_frame.append(eligible)
            if frame.size == 0:
                continue
            for track in eligible:
                try:
                    crop, used_bbox = crop_with_padding(
                        frame,
                        track.bbox,
                        padding=vehicle_padding,
                    )
                except ValueError:
                    # Tracker predictions can briefly leave the image during
                    # camera motion; skip only that crop.
                    continue
                vehicle_crop = _VehicleCrop(
                    track=track,
                    image=crop,
                    bbox=used_bbox,
                )
                indexed_vehicle_crops.append((frame_slot, vehicle_crop))
                if on_vehicle_crop is not None:
                    on_vehicle_crop(track, crop)

        if not indexed_vehicle_crops:
            return results_by_frame

        plate_batches = self.models.predict_plates(
            [item.image for _, item in indexed_vehicle_crops],
            self.plate_settings,
            device=self.device,
        )
        if len(plate_batches) != len(indexed_vehicle_crops):
            raise RuntimeError("plate model returned a different number of batches")

        min_width = int(getattr(self.plate_settings, "min_width", 24))
        min_height = int(getattr(self.plate_settings, "min_height", 8))
        candidates_by_frame: list[list[_PlateCandidate]] = [
            [] for _ in frame_list
        ]
        for (frame_slot, vehicle_crop), detections in zip(
            indexed_vehicle_crops,
            plate_batches,
            strict=True,
        ):
            frame_height, frame_width = frame_list[frame_slot].shape[:2]
            for detection in detections:
                if detection.bbox.width < min_width or detection.bbox.height < min_height:
                    continue
                try:
                    full_bbox = bbox_to_full_frame(
                        BoundingBox(
                            x1=detection.bbox.x1,
                            y1=detection.bbox.y1,
                            x2=detection.bbox.x2,
                            y2=detection.bbox.y2,
                            score=float(detection.confidence),
                        ),
                        vehicle_crop.bbox,
                        frame_width=frame_width,
                        frame_height=frame_height,
                    )
                    local_corners = getattr(detection, "corners", None)
                    full_corners = (
                        corners_to_full_frame(local_corners, vehicle_crop.bbox)
                        if local_corners is not None
                        else None
                    )
                except ValueError:
                    continue
                candidates_by_frame[frame_slot].append(
                    _PlateCandidate(
                        bbox=full_bbox,
                        confidence=float(detection.confidence),
                        source_track=vehicle_crop.track,
                        corners=full_corners,
                    )
                )

        for frame_slot, candidates in enumerate(candidates_by_frame):
            best_by_track: dict[int, _AssignedPlate] = {}
            for candidate in _deduplicate_plate_candidates(candidates):
                track = select_containing_track(
                    candidate.bbox,
                    eligible_by_frame[frame_slot],
                )
                if track is None:
                    continue
                assigned = _AssignedPlate(
                    bbox=candidate.bbox,
                    confidence=candidate.confidence,
                    track=track,
                    corners=candidate.corners,
                )
                current = best_by_track.get(track.track_id)
                if current is None or (
                    assigned.confidence,
                    assigned.bbox.area,
                    -assigned.bbox.x1,
                    -assigned.bbox.y1,
                ) > (
                    current.confidence,
                    current.bbox.area,
                    -current.bbox.x1,
                    -current.bbox.y1,
                ):
                    best_by_track[track.track_id] = assigned

            results_by_frame[frame_slot] = [
                PlateDetection(
                    track_id=item.track.track_id,
                    frame_index=item.track.frame_index,
                    timestamp_seconds=item.track.timestamp_seconds,
                    confidence=item.confidence,
                    vehicle_class=item.track.class_name,
                    vehicle_class_confidence=item.track.confidence,
                    plate_bbox=item.bbox,
                    plate_corners=item.corners,
                )
                for item in sorted(
                    best_by_track.values(), key=lambda item: item.track.track_id
                )
            ]

        if on_plate_crop is not None:
            plate_padding = float(getattr(self.plate_settings, "plate_padding", 0.10))
            for frame, detections in zip(
                frame_list, results_by_frame, strict=True
            ):
                for detection in detections:
                    try:
                        crop = self._crop_plate(
                            frame,
                            detection,
                            padding=plate_padding,
                        )
                    except ValueError:
                        continue
                    on_plate_crop(detection, crop)
        return results_by_frame

    @staticmethod
    def _crop_plate(
        frame: np.ndarray,
        detection: PlateDetection,
        *,
        padding: float,
    ) -> np.ndarray:
        """Use OBB deskewing when corners exist, else preserve legacy cropping."""

        if detection.plate_corners is not None:
            return rectify_plate_crop(
                frame,
                detection.plate_corners,
                padding=padding,
            )
        crop, _ = crop_with_padding(frame, detection.plate_bbox, padding=padding)
        return crop

    def read(
        self,
        frame: np.ndarray,
        tracks: Sequence[TrackDetection],
        *,
        on_vehicle_crop: Callable[[TrackDetection, np.ndarray], None] | None = None,
        on_plate_crop: Callable[[PlateDetection, np.ndarray], None] | None = None,
    ) -> list[OCRObservation]:
        """Compatibility wrapper for detecting and reading one frame."""

        return self.read_many(
            [frame],
            [tracks],
            on_vehicle_crop=on_vehicle_crop,
            on_plate_crop=on_plate_crop,
        )[0]

    def read_many(
        self,
        frames: Sequence[np.ndarray],
        tracks_by_frame: Sequence[Sequence[TrackDetection]],
        *,
        on_vehicle_crop: Callable[[TrackDetection, np.ndarray], None] | None = None,
        on_plate_crop: Callable[[PlateDetection, np.ndarray], None] | None = None,
    ) -> list[list[OCRObservation]]:
        """Detect and OCR crops from many frames in two flattened model batches."""

        frame_list = list(frames)
        track_batches = [list(tracks) for tracks in tracks_by_frame]
        if len(frame_list) != len(track_batches):
            raise ValueError("frames and tracks_by_frame must have the same length")
        plate_batches = self.detect_many(
            frame_list,
            track_batches,
            on_vehicle_crop=on_vehicle_crop,
        )
        observations_by_frame: list[list[OCRObservation]] = [
            [] for _ in frame_list
        ]

        plate_padding = float(getattr(self.plate_settings, "plate_padding", 0.10))
        min_width = int(getattr(self.plate_settings, "min_width", 24))
        min_height = int(getattr(self.plate_settings, "min_height", 8))
        indexed_plate_crops: list[tuple[int, PlateDetection, np.ndarray]] = []
        for frame_slot, (frame, detections) in enumerate(
            zip(frame_list, plate_batches, strict=True)
        ):
            for detection in detections:
                try:
                    crop = self._crop_plate(
                        frame,
                        detection,
                        padding=plate_padding,
                    )
                except ValueError:
                    continue
                indexed_plate_crops.append((frame_slot, detection, crop))
                if on_plate_crop is not None:
                    on_plate_crop(detection, crop)
        if not indexed_plate_crops:
            return observations_by_frame

        character_batches = self.models.predict_characters(
            [crop for _, _, crop in indexed_plate_crops],
            self.character_settings,
            device=self.device,
        )
        if len(character_batches) != len(indexed_plate_crops):
            raise RuntimeError("character model returned a different number of batches")

        for (frame_slot, assigned, crop), characters in zip(
            indexed_plate_crops,
            character_batches,
            strict=True,
        ):
            observation = create_ocr_observation(
                TrackDetection(
                    track_id=assigned.track_id,
                    class_name=assigned.vehicle_class,
                    confidence=assigned.vehicle_class_confidence,
                    bbox=assigned.plate_bbox,
                    frame_index=assigned.frame_index,
                    timestamp_seconds=assigned.timestamp_seconds,
                ),
                assigned.plate_bbox,
                assigned.confidence,
                characters,
                crop,
                min_width=min_width,
                min_height=min_height,
            )
            if observation is not None:
                observations_by_frame[frame_slot].append(observation)
        return observations_by_frame


__all__ = [
    "PLATE_VEHICLE_CLASSES",
    "PlateReader",
    "VIETNAMESE_AUTO_PLATE_PATTERN",
    "VIETNAMESE_MOTO_PLATE_PATTERN",
    "VIETNAMESE_PLATE_PATTERN",
    "assemble_character_text",
    "bbox_iou",
    "bbox_to_crop",
    "bbox_to_full_frame",
    "calculate_crop_quality",
    "clamp_bbox",
    "cluster_character_rows",
    "corners_to_full_frame",
    "create_ocr_observation",
    "crop_with_padding",
    "is_valid_vietnamese_plate",
    "mean_character_confidence",
    "normalize_plate_text",
    "order_character_detections",
    "padded_bbox",
    "rectify_plate_crop",
    "select_containing_track",
    "suppress_horizontal_overlapping_characters",
    "suppress_overlapping_characters",
]
