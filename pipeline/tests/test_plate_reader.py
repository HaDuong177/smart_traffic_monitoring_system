from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import pytest

from plate_pipeline.plate_reader import (
    PlateReader,
    assemble_character_text,
    bbox_iou,
    bbox_to_crop,
    bbox_to_full_frame,
    calculate_crop_quality,
    cluster_character_rows,
    corners_to_full_frame,
    create_ocr_observation,
    crop_with_padding,
    is_valid_vietnamese_plate,
    normalize_plate_text,
    order_character_detections,
    padded_bbox,
    rectify_plate_crop,
    select_containing_track,
    suppress_horizontal_overlapping_characters,
    suppress_overlapping_characters,
)
from plate_pipeline.schemas import BoundingBox, CharacterDetection, TrackDetection


def box(x1: float, y1: float, x2: float, y2: float, score: float = 1.0) -> BoundingBox:
    return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2, score=score)


def char(
    label: str,
    x: float,
    y: float,
    *,
    confidence: float = 0.9,
    width: float = 8,
    height: float = 12,
) -> CharacterDetection:
    return CharacterDetection(
        label=label,
        confidence=confidence,
        bbox=box(x, y, x + width, y + height, confidence),
    )


def test_padded_crop_clamps_to_frame_and_uses_outward_rounding() -> None:
    image = np.arange(10 * 20 * 3, dtype=np.uint8).reshape(10, 20, 3)
    source = box(1.5, 1.5, 11.5, 6.5, score=0.73)

    crop, used_bbox = crop_with_padding(image, source, padding=0.2)

    assert used_bbox.to_xyxy() == pytest.approx((0, 0, 14, 8))
    assert used_bbox.score == pytest.approx(0.73)
    assert crop.shape == (8, 14, 3)
    np.testing.assert_array_equal(crop, image[0:8, 0:14])
    crop[0, 0] = 0
    assert not np.shares_memory(crop, image)


def test_padded_bbox_rejects_non_intersecting_or_invalid_input() -> None:
    with pytest.raises(ValueError, match="does not intersect"):
        padded_bbox(box(30, 30, 40, 40), 0, frame_width=20, frame_height=10)
    with pytest.raises(ValueError, match="padding"):
        padded_bbox(box(1, 1, 2, 2), -0.1, frame_width=20, frame_height=10)


def test_bbox_coordinate_mapping_round_trip_and_optional_clamp() -> None:
    crop_bbox = box(100, 40, 220, 100)
    local = box(12, 8, 52, 28, score=0.8)

    full = bbox_to_full_frame(local, crop_bbox)

    assert full.to_xyxy() == pytest.approx((112, 48, 152, 68))
    assert bbox_to_crop(full, crop_bbox).to_xyxy() == pytest.approx(local.to_xyxy())
    overflowing = box(110, 50, 140, 80, score=0.7)
    clamped = bbox_to_full_frame(
        overflowing,
        crop_bbox,
        frame_width=230,
        frame_height=110,
    )
    assert clamped.to_xyxy() == pytest.approx((210, 90, 230, 110))


def test_obb_corner_mapping_adds_vehicle_crop_offset() -> None:
    result = corners_to_full_frame(
        ((1, 2), (9, 2), (9, 6), (1, 6)),
        box(100, 40, 220, 100),
    )

    np.testing.assert_allclose(result, ((101, 42), (109, 42), (109, 46), (101, 46)))


def test_rectify_plate_crop_deskews_to_landscape() -> None:
    image = np.zeros((120, 140, 3), dtype=np.uint8)
    corners = cv2.boxPoints(((70.0, 60.0), (80.0, 24.0), 27.0))
    cv2.fillConvexPoly(image, corners.astype(np.int32), (255, 255, 255))

    crop = rectify_plate_crop(image, corners, padding=0.0)

    assert crop.shape[1] > crop.shape[0]
    assert crop.shape[1] / crop.shape[0] == pytest.approx(80 / 24, rel=0.12)
    assert float(crop.mean()) > 220


def test_bbox_iou() -> None:
    assert bbox_iou(box(0, 0, 10, 10), box(5, 0, 15, 10)) == pytest.approx(1 / 3)
    assert bbox_iou(box(0, 0, 1, 1), box(2, 2, 3, 3)) == 0


def test_class_agnostic_overlap_suppression_keeps_best_label() -> None:
    low = char("8", 10, 10, confidence=0.55)
    high = char("B", 10.2, 10.1, confidence=0.94)
    separate = char("2", 30, 10, confidence=0.8)

    result = suppress_overlapping_characters([low, separate, high], iou_threshold=0.5)

    assert [detection.character for detection in result] == ["2", "B"]


def test_single_row_order_tolerates_vertical_jitter() -> None:
    detections = [
        char("F", 30, 10),
        char("3", 0, 9),
        char("0", 15, 12),
        char("1", 45, 8),
    ]

    rows = cluster_character_rows(detections)

    assert len(rows) == 1
    assert [item.character for item in rows[0]] == ["3", "0", "F", "1"]
    assert [item.character for item in order_character_detections(detections)] == [
        "3",
        "0",
        "F",
        "1",
    ]


def test_two_row_order_uses_top_then_bottom_and_preserves_raw_newline() -> None:
    detections = [
        char("4", 15, 30),
        char("3", 0, 30),
        char("F", 15, 2),
        char("0", 8, 0),
        char("1", 30, 31),
        char("3", 0, 1),
    ]

    raw_text, ordered = assemble_character_text(detections)

    assert raw_text == "30F\n341"
    assert [item.character for item in ordered] == list("30F341")
    assert normalize_plate_text(raw_text) == "30F341"


@pytest.mark.parametrize(
    ("raw", "normalized", "valid"),
    [
        ("30f-12345", "30F12345", True),
        ("29 LD.123456", "29LD123456", True),
        ("59-a1 / 1234", "59A11234", True),
        ("3OF12345", "3OF12345", False),
        ("30-F-123", "30F123", False),
        ("30F12345678", "30F12345678", False),
    ],
)
def test_normalize_and_soft_vietnamese_format(
    raw: str,
    normalized: str,
    valid: bool,
) -> None:
    assert normalize_plate_text(raw) == normalized
    assert is_valid_vietnamese_plate(raw) is valid


def test_crop_quality_accounts_for_size_and_sharpness() -> None:
    uniform = np.full((16, 48, 3), 127, dtype=np.uint8)
    checkerboard = np.indices((16, 48)).sum(axis=0) % 2 * 255
    sharp = np.repeat(checkerboard[..., None].astype(np.uint8), 3, axis=2)
    too_small = sharp[:4, :12]

    assert calculate_crop_quality(uniform) == 0
    assert calculate_crop_quality(sharp) == pytest.approx(1.0)
    assert 0 < calculate_crop_quality(too_small) < calculate_crop_quality(sharp)
    assert calculate_crop_quality(np.array([], dtype=np.uint8)) == 0


def test_create_observation_suppresses_duplicates_and_calculates_fields() -> None:
    track = TrackDetection(
        frame_index=42,
        timestamp_seconds=4.2,
        track_id=7,
        class_name="car",
        confidence=0.88,
        bbox=box(10, 20, 200, 140),
    )
    characters = [
        char("3", 0, 1, confidence=0.91),
        char("0", 10, 0, confidence=0.92),
        char("F", 20, 1, confidence=0.93),
        char("1", 30, 0, confidence=0.94),
        char("2", 40, 1, confidence=0.95),
        char("3", 50, 0, confidence=0.96),
        char("4", 60, 1, confidence=0.97),
        char("5", 70, 0, confidence=0.98),
        char("S", 70.1, 0.1, confidence=0.5),
    ]
    checkerboard = np.indices((16, 96)).sum(axis=0) % 2 * 255
    crop = np.repeat(checkerboard[..., None].astype(np.uint8), 3, axis=2)
    plate_bbox = box(80, 100, 176, 116, score=0.9)

    observation = create_ocr_observation(
        track,
        plate_bbox,
        0.9,
        characters,
        crop,
    )

    assert observation is not None
    assert observation.track_id == 7
    assert observation.frame_index == 42
    assert observation.timestamp_seconds == pytest.approx(4.2)
    assert observation.raw_text == "30F12345"
    assert observation.normalized_text == "30F12345"
    assert observation.mean_character_confidence == pytest.approx(0.945)
    assert observation.quality_score == pytest.approx(1.0)
    assert observation.vehicle_class == "car"
    assert observation.vehicle_class_confidence == pytest.approx(0.88)
    assert observation.plate_bbox == plate_bbox
    assert observation.valid_format is True
    assert observation.weight == pytest.approx((0.5 * 0.9 + 0.5 * 0.945) * 1.0)


def test_create_observation_uses_035_overlap_threshold_by_default() -> None:
    track = TrackDetection(track_id=1, class_name="car", confidence=0.9, bbox=box(0, 0, 100, 50))
    characters = [
        char("3", 0, 0), char("0", 10, 0), char("F", 20, 0),
        char("1", 30, 0), char("2", 40, 0), char("3", 50, 0),
        char("4", 60, 0), char("5", 70, 0, confidence=0.95),
        # IoU is ~0.37: suppressed at 0.35 but not at the old 0.70.
        char("S", 73.7, 0, confidence=0.70),
    ]
    crop = np.indices((16, 96)).sum(axis=0) % 2 * 255
    crop = np.repeat(crop[..., None].astype(np.uint8), 3, axis=2)

    observation = create_ocr_observation(
        track, box(0, 0, 96, 16), 0.9, characters, crop
    )

    assert observation is not None
    assert observation.normalized_text == "30F12345"


def test_create_observation_returns_none_without_characters() -> None:
    track = TrackDetection(
        frame_index=0,
        timestamp_seconds=0,
        track_id=1,
        class_name="truck",
        confidence=0.7,
        bbox=box(0, 0, 50, 50),
    )
    crop = np.zeros((8, 24, 3), dtype=np.uint8)

    assert create_ocr_observation(track, box(1, 1, 20, 8), 0.8, [], crop) is None


def test_select_containing_track_uses_smallest_vehicle_box() -> None:
    large = TrackDetection(
        track_id=1,
        class_name="bus",
        confidence=0.9,
        bbox=box(0, 0, 200, 200),
    )
    tight = TrackDetection(
        track_id=2,
        class_name="car",
        confidence=0.7,
        bbox=box(50, 50, 150, 150),
    )
    person = TrackDetection(
        track_id=3,
        class_name="person",
        confidence=0.99,
        bbox=box(60, 60, 120, 120),
    )

    assert select_containing_track(box(80, 80, 100, 90), [large, tight, person]) == tight
    assert select_containing_track(box(210, 210, 220, 220), [large, tight]) is None


def test_plate_aspect_ratio_is_a_soft_assignment_score() -> None:
    motorcycle = TrackDetection(
        track_id=1,
        class_name="motorcycle",
        confidence=0.9,
        bbox=box(0, 0, 300, 300),
    )
    tight_car = TrackDetection(
        track_id=2,
        class_name="car",
        confidence=0.9,
        bbox=box(80, 80, 130, 150),
    )

    # Strong geometry can beat the square-plate motorcycle preference.
    assert select_containing_track(box(95, 120, 115, 140), [motorcycle, tight_car]) == tight_car
    # A horizontal plate still falls back to motorcycle when that is the only
    # geometrically valid candidate instead of being discarded.
    assert select_containing_track(box(100, 120, 140, 135), [motorcycle]) == motorcycle


@dataclass
class PlateSettings:
    vehicle_padding: float = 0.0
    plate_padding: float = 0.0
    scan_every_n_frames: int = 1
    min_width: int = 24
    min_height: int = 8


@dataclass
class CharacterSettings:
    imgsz: int = 640


@dataclass(frozen=True)
class FakeRawDetection:
    bbox: BoundingBox
    confidence: float
    corners: tuple[tuple[float, float], ...] | None = None


class FakeModels:
    def __init__(self) -> None:
        self.plate_calls: list[list[np.ndarray]] = []
        self.character_calls: list[list[np.ndarray]] = []

    def predict_plates(self, crops, settings, *, device):
        self.plate_calls.append(crops)
        # The same full-frame plate is detected once in each overlapping crop.
        return [
            [FakeRawDetection(box(40, 40, 72, 52), 0.91)],
            [FakeRawDetection(box(0, 0, 32, 12), 0.82)],
        ]

    def predict_characters(self, crops, settings, *, device):
        self.character_calls.append(crops)
        return [
            [
                char("3", 0, 0, width=3),
                char("0", 4, 0, width=3),
                char("F", 8, 0, width=3),
                char("1", 12, 0, width=3),
                char("2", 16, 0, width=3),
                char("3", 20, 0, width=3),
                char("4", 24, 0, width=3),
                char("5", 28, 0, width=3),
            ]
        ]


def test_plate_reader_batches_deduplicates_and_routes_supported_vehicles() -> None:
    frame = np.indices((120, 180)).sum(axis=0) % 2 * 255
    frame = np.repeat(frame[..., None].astype(np.uint8), 3, axis=2)
    tracks = [
        TrackDetection(
            track_id=5,
            class_name="car",
            confidence=0.8,
            bbox=box(10, 10, 100, 90),
            frame_index=2,
            timestamp_seconds=0.2,
        ),
        TrackDetection(
            track_id=9,
            class_name="truck",
            confidence=0.7,
            bbox=box(50, 50, 170, 115),
            frame_index=2,
            timestamp_seconds=0.2,
        ),
        TrackDetection(
            track_id=12,
            class_name="person",
            confidence=0.9,
            bbox=box(0, 0, 30, 100),
            frame_index=2,
            timestamp_seconds=0.2,
        ),
    ]
    models = FakeModels()
    reader = PlateReader(models, PlateSettings(), CharacterSettings(), "cpu")

    observations = reader.read(frame, tracks)

    assert len(models.plate_calls) == 1
    assert len(models.plate_calls[0]) == 2
    assert len(models.character_calls) == 1
    assert len(models.character_calls[0]) == 1
    assert len(observations) == 1
    assert observations[0].track_id == 5
    assert observations[0].normalized_text == "30F12345"
    assert observations[0].plate_confidence == pytest.approx(0.91)


def test_plate_reader_respects_scan_interval_without_calling_models() -> None:
    models = FakeModels()
    settings = PlateSettings(scan_every_n_frames=3)
    reader = PlateReader(models, settings, CharacterSettings(), "cpu")
    track = TrackDetection(
        track_id=1,
        class_name="motorcycle",
        confidence=0.8,
        bbox=box(0, 0, 50, 50),
        frame_index=2,
    )

    assert reader.read(np.zeros((60, 60, 3), dtype=np.uint8), [track]) == []
    assert models.plate_calls == []


def test_plate_reader_propagates_obb_corners_and_deskews_callback_crop() -> None:
    class ObbModels:
        def predict_plates(self, crops, settings, *, device):
            corners = tuple(
                tuple(float(value) for value in point)
                for point in cv2.boxPoints(((55.0, 50.0), (60.0, 18.0), 25.0))
            )
            xs = [point[0] for point in corners]
            ys = [point[1] for point in corners]
            detection = FakeRawDetection(
                box(min(xs), min(ys), max(xs), max(ys)),
                0.94,
                corners,
            )
            return [[detection] for _ in crops]

    frame = np.zeros((120, 150, 3), dtype=np.uint8)
    track = TrackDetection(
        track_id=4,
        class_name="car",
        confidence=0.9,
        bbox=box(10, 10, 120, 110),
    )
    callback_crops: list[np.ndarray] = []
    reader = PlateReader(ObbModels(), PlateSettings(), CharacterSettings(), "cpu")

    detections = reader.detect(
        frame,
        [track],
        on_plate_crop=lambda _detection, crop: callback_crops.append(crop),
    )

    assert len(detections) == 1
    assert detections[0].plate_corners is not None
    assert min(point[0] for point in detections[0].plate_corners) > 10
    assert min(point[1] for point in detections[0].plate_corners) > 10
    assert len(callback_crops) == 1
    assert callback_crops[0].shape[1] > callback_crops[0].shape[0]


def test_plate_reader_batches_across_frames_without_cross_frame_deduplication() -> None:
    class ManyFrameModels:
        def __init__(self) -> None:
            self.plate_batch_sizes: list[int] = []
            self.character_batch_sizes: list[int] = []

        def predict_plates(self, crops, settings, *, device):
            self.plate_batch_sizes.append(len(crops))
            return [
                [FakeRawDetection(box(20, 20, 60, 36), 0.9)]
                for _ in crops
            ]

        def predict_characters(self, crops, settings, *, device):
            self.character_batch_sizes.append(len(crops))
            detections = [
                char("3", 0, 0, width=3),
                char("0", 4, 0, width=3),
                char("F", 8, 0, width=3),
                char("1", 12, 0, width=3),
                char("2", 16, 0, width=3),
                char("3", 20, 0, width=3),
                char("4", 24, 0, width=3),
                char("5", 28, 0, width=3),
            ]
            return [list(detections) for _ in crops]

    frames = [
        np.indices((100, 120)).sum(axis=0) % 2 * 255
        for _ in range(2)
    ]
    frames = [
        np.repeat(frame[..., None].astype(np.uint8), 3, axis=2)
        for frame in frames
    ]
    tracks_by_frame = [
        [
            TrackDetection(
                track_id=7,
                class_name="car",
                confidence=0.9,
                bbox=box(0, 0, 100, 80),
                frame_index=frame_index,
                timestamp_seconds=frame_index / 10,
            )
        ]
        for frame_index in range(2)
    ]
    models = ManyFrameModels()
    reader = PlateReader(models, PlateSettings(), CharacterSettings(), "cpu")

    batches = reader.read_many(frames, tracks_by_frame)

    assert models.plate_batch_sizes == [2]
    assert models.character_batch_sizes == [2]
    assert [len(batch) for batch in batches] == [1, 1]
    assert [batch[0].frame_index for batch in batches] == [0, 1]
    assert [batch[0].normalized_text for batch in batches] == [
        "30F12345",
        "30F12345",
    ]


def test_suppress_horizontal_overlapping_characters_filters_competing_boxes() -> None:
    c_2 = char("2", 10, 10, confidence=0.95)
    c_9 = char("9", 22, 10, confidence=0.92)
    c_dup9 = char("P", 23, 10, confidence=0.70)
    c_Y = char("Y", 36, 10, confidence=0.90)
    c_5 = char("5", 50, 10, confidence=0.95)

    raw_text, ordered = assemble_character_text([c_2, c_9, c_dup9, c_Y, c_5])
    assert raw_text == "29Y5"
    assert [c.label for c in ordered] == ["2", "9", "Y", "5"]


def test_horizontal_nms_resolves_complete_overlap_group() -> None:
    detections = [
        char("3", 0, 0),
        char("0", 12, 0),
        char("1", 24.0, 0, confidence=0.99),
        char("F", 24.8, 0, confidence=0.85),
        char("E", 25.6, 0, confidence=0.75),
        char("1", 38, 0),
        char("2", 50, 0),
        char("3", 62, 0),
        char("4", 74, 0),
        char("5", 86, 0),
    ]

    raw_text, ordered = assemble_character_text(detections)

    assert raw_text == "30F12345"
    assert len(ordered) == 8
