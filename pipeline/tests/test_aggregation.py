from dataclasses import replace
import pytest

from plate_pipeline.aggregation import (
    TemporalPlateAggregator,
    character_confidence,
    interpolate_plate_observations,
    interpolate_track_detections,
)
from plate_pipeline.schemas import BoundingBox, OCRObservation, TrackDetection


def _bbox() -> BoundingBox:
    return BoundingBox(10.0, 10.0, 110.0, 60.0, score=0.9)


def _detection(
    track_id: int,
    frame_index: int,
    timestamp_seconds: float,
    *,
    class_name: str = "car",
    confidence: float = 0.9,
) -> TrackDetection:
    class_ids = {
        "person": 0,
        "bicycle": 1,
        "truck": 2,
        "car": 3,
        "motorcycle": 4,
        "bus": 5,
    }
    return TrackDetection(
        track_id=track_id,
        class_id=class_ids[class_name],
        class_name=class_name,
        confidence=confidence,
        bbox=_bbox(),
        frame_index=frame_index,
        timestamp_seconds=timestamp_seconds,
    )


def _observation(
    track_id: int,
    frame_index: int,
    timestamp_seconds: float,
    text: str = "30A12345",
    *,
    character_confidence_value: float = 0.9,
    plate_confidence: float = 0.1,
    quality_score: float = 0.1,
    valid_format: bool = True,
    vehicle_class: str = "car",
) -> OCRObservation:
    return OCRObservation(
        track_id=track_id,
        frame_index=frame_index,
        timestamp_seconds=timestamp_seconds,
        raw_text=text,
        normalized_text=text,
        plate_confidence=plate_confidence,
        mean_character_confidence=character_confidence_value,
        quality_score=quality_score,
        vehicle_class=vehicle_class,
        vehicle_class_confidence=0.9,
        plate_bbox=_bbox(),
        valid_format=valid_format,
    )


def _aggregator(threshold: float = 0.60) -> TemporalPlateAggregator:
    return TemporalPlateAggregator(min_character_confidence=threshold)


def test_final_confidence_only_uses_mean_character_confidence() -> None:
    observation = _observation(
        1,
        1,
        0.1,
        character_confidence_value=0.72,
        plate_confidence=0.01,
        quality_score=0.01,
    )
    assert character_confidence(observation) == pytest.approx(0.72)

    aggregator = _aggregator()
    aggregator.add_observation(observation)
    decision = aggregator.decision_for_track(1)
    assert decision is not None
    assert decision.confidence == pytest.approx(0.72)
    assert decision.status == "accepted"


def test_largest_total_confidence_wins() -> None:
    aggregator = _aggregator()
    aggregator.add_observations(
        [
            _observation(1, 1, 0.1, "30A12345", character_confidence_value=0.61),
            _observation(1, 2, 0.2, "30A12345", character_confidence_value=0.63),
            _observation(1, 3, 0.3, "30A12346", character_confidence_value=0.99),
        ]
    )

    decision = aggregator.decision_for_track(1)
    assert decision is not None
    assert decision.text == "30A12345"
    assert decision.observation_count == 2
    assert decision.confidence == pytest.approx(0.62)
    assert decision.status == "accepted"


def test_one_strong_frame_can_outvote_more_weak_frames() -> None:
    aggregator = _aggregator(threshold=0.0)
    aggregator.add_observations(
        [
            _observation(1, 1, 0.1, "30A12345", character_confidence_value=0.20),
            _observation(1, 2, 0.2, "30A12345", character_confidence_value=0.20),
            _observation(1, 3, 0.3, "30B12345", character_confidence_value=0.90),
        ]
    )

    decision = aggregator.decision_for_track(1)
    assert decision is not None
    assert decision.text == "30B12345"
    assert decision.observation_count == 1
    assert decision.confidence == pytest.approx(0.90)


def test_repeated_invalid_partial_does_not_hide_a_valid_plate() -> None:
    aggregator = _aggregator()
    aggregator.add_observations(
        [
            _observation(
                1,
                frame,
                frame / 10,
                "60822",
                character_confidence_value=0.95,
                valid_format=False,
            )
            for frame in range(1, 7)
        ]
    )
    aggregator.add_observation(
        _observation(
            1,
            7,
            0.7,
            "30A60822",
            character_confidence_value=0.70,
            valid_format=True,
        )
    )

    decision = aggregator.decision_for_track(1)
    assert decision is not None
    assert decision.text == "30A60822"
    assert decision.observation_count == 1
    assert decision.confidence == pytest.approx(0.70)
    assert decision.status == "accepted"


def test_weight_tie_uses_mean_confidence_then_text() -> None:
    aggregator = _aggregator()
    aggregator.add_observations(
        [
            _observation(1, 1, 0.1, "30A12345", character_confidence_value=0.70),
            _observation(1, 2, 0.2, "30B12345", character_confidence_value=0.80),
        ]
    )
    assert aggregator.decision_for_track(1).text == "30B12345"  # type: ignore[union-attr]

    lexical = _aggregator()
    lexical.add_observations(
        [
            _observation(1, 1, 0.1, "30B12345", character_confidence_value=0.70),
            _observation(1, 2, 0.2, "30A12345", character_confidence_value=0.70),
        ]
    )
    assert lexical.decision_for_track(1).text == "30A12345"  # type: ignore[union-attr]


def test_same_track_and_frame_counts_only_once() -> None:
    aggregator = _aggregator()
    aggregator.add_observation(
        _observation(1, 5, 0.5, "30A12345", character_confidence_value=0.65)
    )
    aggregator.add_observation(
        _observation(1, 5, 0.5, "30A12345", character_confidence_value=0.90)
    )

    decision = aggregator.decision_for_track(1)
    assert decision is not None
    assert decision.observation_count == 1
    assert decision.confidence == pytest.approx(0.90)


@pytest.mark.parametrize(
    ("text", "confidence", "valid_format", "expected"),
    [
        ("30A12345", 0.60, True, "accepted"),
        ("30A12345", 0.59, True, "unknown"),
        ("60822", 0.99, False, "unknown"),
        ("3H107465", 0.99, False, "unknown"),
    ],
)
def test_unknown_when_confidence_or_format_is_invalid(
    text: str,
    confidence: float,
    valid_format: bool,
    expected: str,
) -> None:
    aggregator = _aggregator()
    aggregator.add_observation(
        _observation(
            1,
            1,
            0.1,
            text,
            character_confidence_value=confidence,
            valid_format=valid_format,
        )
    )
    assert aggregator.decision_for_track(1).status == expected  # type: ignore[union-attr]


def test_vehicle_without_any_ocr_is_emitted_as_unknown() -> None:
    aggregator = _aggregator()
    aggregator.add_track_detections(
        [_detection(8, 10, 1.0), _detection(8, 20, 2.0)]
    )

    result = aggregator.finalize()
    assert len(result) == 1
    assert result[0].id == 8
    assert result[0].status == "unknown"
    assert result[0].confidence == 0.0
    assert result[0].to_output_dict() == {
        "object_id": 8,
        "class": "car",
        "note": "unknown",
        "color": "#46DC46",
        "start_time_ms": 1000,
        "detect_time_ms": 1000,
        "end_time_ms": 2000,
        "thumbnail": "uploads/ai_events/8.jpg",
        "detections": [],
    }


def test_non_plate_object_track_is_not_emitted() -> None:
    aggregator = _aggregator()
    aggregator.add_track_detection(
        _detection(3, 0, 0.0, class_name="person")
    )
    assert aggregator.finalize() == []


def test_equal_accepted_plate_merges_track_ids_to_minimum_canonical_id() -> None:
    aggregator = _aggregator()
    for track_id, start, end, confidence, class_name in (
        (17, 10, 20, 0.70, "car"),
        (42, 30, 50, 0.90, "truck"),
    ):
        aggregator.add_track_detections(
            [
                _detection(
                    track_id,
                    start,
                    start / 10,
                    confidence=confidence,
                    class_name=class_name,
                ),
                _detection(
                    track_id,
                    end,
                    end / 10,
                    confidence=confidence,
                    class_name=class_name,
                ),
            ]
        )
        aggregator.add_observation(
            _observation(
                track_id,
                start + 1,
                (start + 1) / 10,
                character_confidence_value=confidence,
                vehicle_class=class_name,
            )
        )

    results = aggregator.finalize()
    assert len(results) == 1
    result = results[0]
    assert result.id == 17
    assert result.text == "30A12345"
    assert result.status == "accepted"
    assert result.confidence == pytest.approx(0.80)
    assert result.appearances[0].track_ids == [17, 42]
    assert result.to_output_dict()["start_time_ms"] == 1000
    assert result.to_output_dict()["end_time_ms"] == 5000


def test_equal_plate_tracks_are_not_merged_when_lifetimes_overlap() -> None:
    aggregator = _aggregator()
    for track_id, start, end in ((17, 10, 30), (42, 20, 40)):
        aggregator.add_track_detections(
            [_detection(track_id, start, start / 10), _detection(track_id, end, end / 10)]
        )
        aggregator.add_observation(_observation(track_id, start + 1, (start + 1) / 10))

    results = aggregator.finalize()

    assert [result.id for result in results] == [17, 42]
    assert [result.appearances[0].track_ids for result in results] == [[17], [42]]


def test_unknown_tracks_are_never_merged() -> None:
    aggregator = _aggregator()
    for track_id in (1, 2):
        aggregator.add_track_detection(_detection(track_id, track_id, track_id / 10))
        aggregator.add_observation(
            _observation(
                track_id,
                track_id,
                track_id / 10,
                "60822",
                character_confidence_value=0.95,
                valid_format=False,
            )
        )
    results = aggregator.finalize()
    assert [result.id for result in results] == [1, 2]
    assert all(result.status == "unknown" for result in results)


def test_track_class_vote_and_span_are_preserved() -> None:
    aggregator = _aggregator()
    aggregator.add_track_detections(
        [
            _detection(7, 10, 1.0, class_name="car", confidence=0.9),
            _detection(7, 11, 1.1, class_name="truck", confidence=0.4),
            _detection(7, 12, 1.2, class_name="truck", confidence=0.4),
        ]
    )
    aggregator.add_observation(_observation(7, 11, 1.1))

    decision = aggregator.decision_for_track(7)
    assert decision is not None
    assert decision.vehicle_class == "car"
    assert decision.span.start_frame == 10
    assert decision.span.end_frame == 12
    assert decision.span.class_confidence == pytest.approx(0.9 / 1.7)


def test_finalize_is_idempotent_and_reset_clears_state() -> None:
    aggregator = _aggregator()
    aggregator.add_track_detection(_detection(1, 0, 0.0))
    assert aggregator.finalize() == aggregator.finalize()
    aggregator.reset()
    assert aggregator.finalize() == []


def test_invalid_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="min_character_confidence"):
        TemporalPlateAggregator(min_character_confidence=1.1)


def test_interpolate_plate_observations_fills_missing_frames() -> None:
    v1 = TrackDetection(
        track_id=1,
        class_id=3,
        class_name="car",
        confidence=0.9,
        bbox=BoundingBox(100.0, 100.0, 200.0, 200.0),
        frame_index=1,
        timestamp_seconds=0.1,
    )
    v2 = TrackDetection(
        track_id=1,
        class_id=3,
        class_name="car",
        confidence=0.9,
        bbox=BoundingBox(110.0, 110.0, 210.0, 210.0),
        frame_index=2,
        timestamp_seconds=0.2,
    )
    v3 = TrackDetection(
        track_id=1,
        class_id=3,
        class_name="car",
        confidence=0.9,
        bbox=BoundingBox(120.0, 120.0, 220.0, 220.0),
        frame_index=3,
        timestamp_seconds=0.3,
    )

    obs1 = _observation(1, 1, 0.1, "30A12345")
    obs1 = replace(obs1, plate_bbox=BoundingBox(130.0, 170.0, 170.0, 190.0))

    obs3 = _observation(1, 3, 0.3, "30A12345")
    obs3 = replace(obs3, plate_bbox=BoundingBox(150.0, 190.0, 190.0, 210.0))

    frame_tracks = {1: [v1], 2: [v2], 3: [v3]}
    frame_obs = {1: [obs1], 2: [], 3: [obs3]}

    interpolated = interpolate_plate_observations(frame_tracks, frame_obs)

    assert len(interpolated[2]) == 1
    interp_obs = interpolated[2][0]
    assert interp_obs.track_id == 1
    assert interp_obs.frame_index == 2
    assert interp_obs.plate_bbox.x1 > v2.bbox.x1
    assert interp_obs.plate_bbox.x2 < v2.bbox.x2
    assert interp_obs.plate_bbox.y1 > v2.bbox.y1
    assert interp_obs.plate_bbox.y2 < v2.bbox.y2


def test_plate_interpolation_uses_time_varying_relative_boxes_and_endpoints() -> None:
    tracks = {
        frame: [replace(_detection(1, frame, frame / 10), bbox=BoundingBox(100, 100, 200, 200))]
        for frame in range(0, 5)
    }
    left = replace(_observation(1, 1, 0.1), plate_bbox=BoundingBox(110, 150, 130, 170))
    right = replace(_observation(1, 3, 0.3), plate_bbox=BoundingBox(150, 170, 180, 190))

    result = interpolate_plate_observations(
        tracks, {0: [], 1: [left], 2: [], 3: [right], 4: []}
    )

    assert result[0][0].plate_bbox.to_xyxy() == pytest.approx((110, 150, 130, 170))
    assert result[2][0].plate_bbox.to_xyxy() == pytest.approx((130, 160, 155, 180))
    assert result[4][0].plate_bbox.to_xyxy() == pytest.approx((150, 170, 180, 190))


def test_track_interpolation_fills_frame_stride_gaps() -> None:
    left = replace(_detection(7, 0, 0.0), bbox=BoundingBox(0, 10, 100, 60))
    right = replace(_detection(7, 2, 0.2), bbox=BoundingBox(20, 30, 120, 80))

    result = interpolate_track_detections(
        {0: [left], 1: [], 2: [right]}, frame_timestamps={0: 0.0, 1: 0.1, 2: 0.2}
    )

    middle = result[1][0]
    assert middle.frame_index == 1
    assert middle.timestamp_seconds == pytest.approx(0.1)
    assert middle.bbox.to_xyxy() == pytest.approx((10, 20, 110, 70))
