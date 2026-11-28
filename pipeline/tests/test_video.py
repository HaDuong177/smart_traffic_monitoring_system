from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

import plate_pipeline.video as video_module
from plate_pipeline.schemas import BoundingBox, OCRObservation, TrackDetection
from plate_pipeline.video import (
    AnnotatedVideoWriter,
    VideoReader,
    annotate_frame,
    format_timestamp,
    verify_output_video,
)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0.0, "00:00:00.000"), (61.234, "00:01:01.234"), (3661.2, "01:01:01.200")],
)
def test_format_timestamp(seconds: float, expected: str) -> None:
    assert format_timestamp(seconds) == expected


@pytest.mark.parametrize(("width", "height"), [(96, 64), (64, 96)])
def test_reader_and_writer_preserve_video_shape_fps_and_frames(
    make_video, tmp_path: Path, width: int, height: int
) -> None:
    source = make_video(width=width, height=height, frames=3)
    run_directory = tmp_path / "run"
    run_directory.mkdir()

    with VideoReader(source) as reader:
        assert (reader.info.width, reader.info.height) == (width, height)
        assert reader.info.fps == pytest.approx(10.0, rel=0.02)
        writer = AnnotatedVideoWriter(run_directory, reader.info)
        packets = list(reader)
        for packet in packets:
            writer.write(packet.frame)
        output = writer.finish()

    assert len(packets) == 3
    assert [packet.frame_index for packet in packets] == [0, 1, 2]
    assert all(
        right.timestamp_seconds > left.timestamp_seconds
        for left, right in zip(packets, packets[1:], strict=False)
    )
    assert output.name == "annotated.mp4"
    assert not (run_directory / "annotated.partial.mp4").exists()

    capture = cv2.VideoCapture(str(output))
    assert capture.isOpened()
    assert int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)) == width
    assert int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) == height
    assert capture.get(cv2.CAP_PROP_FPS) == pytest.approx(10.0, rel=0.05)
    decoded = 0
    while capture.read()[0]:
        decoded += 1
    capture.release()
    assert decoded == 3
    with VideoReader(source) as verification_reader:
        expected_info = verification_reader.info
    verify_output_video(output, expected_info, expected_frames=3)


def test_prefetched_reader_matches_synchronous_reader(make_video) -> None:
    source = make_video(frames=7)

    with VideoReader(source) as reader:
        synchronous = list(reader)
    with VideoReader(source, prefetch_frames=3) as reader:
        prefetched = list(reader)

    assert [packet.frame_index for packet in prefetched] == list(range(7))
    assert [packet.timestamp_seconds for packet in prefetched] == pytest.approx(
        [packet.timestamp_seconds for packet in synchronous]
    )
    for expected, actual in zip(synchronous, prefetched, strict=True):
        np.testing.assert_array_equal(actual.frame, expected.frame)


def test_prefetched_reader_can_close_when_consumer_stops_early(make_video) -> None:
    source = make_video(frames=20)
    reader = VideoReader(source, prefetch_frames=1)
    with reader:
        packet = next(iter(reader))
        assert packet.frame_index == 0

    assert reader._prefetch_thread is not None
    assert not reader._prefetch_thread.is_alive()


def test_annotation_returns_copy_and_draws_object_and_plate() -> None:
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    track = TrackDetection(
        track_id=7,
        class_name="car",
        confidence=0.9,
        bbox=BoundingBox(10, 10, 100, 70),
    )
    observation = OCRObservation(
        track_id=7,
        frame_index=0,
        timestamp_seconds=0.0,
        raw_text="30F12345",
        normalized_text="30F12345",
        plate_confidence=0.9,
        mean_character_confidence=0.9,
        quality_score=1.0,
        vehicle_class="car",
        vehicle_class_confidence=0.9,
        plate_bbox=BoundingBox(45, 50, 80, 65),
        valid_format=True,
    )

    rendered = annotate_frame(frame, [track], [observation])

    assert rendered is not frame
    assert np.count_nonzero(frame) == 0
    assert np.count_nonzero(rendered) > 0


@pytest.mark.parametrize(
    ("status", "text", "expected"),
    [
        ("accepted", "30F12345", "car #7 | 30F12345"),
        ("unknown", "", "car #7 | UNKNOWN"),
    ],
)
def test_annotation_always_uses_final_track_decision(
    monkeypatch: pytest.MonkeyPatch, status: str, text: str, expected: str
) -> None:
    labels: list[str] = []

    def capture_label(
        _image, label: str, _origin, _color, *, scale: float
    ) -> None:
        del scale
        labels.append(label)

    monkeypatch.setattr(video_module, "_draw_label", capture_label)
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    track = TrackDetection(
        track_id=7,
        class_name="car",
        confidence=0.9,
        bbox=BoundingBox(10, 10, 100, 70),
    )
    decision = SimpleNamespace(status=status, text=text)

    annotate_frame(
        frame,
        [track],
        [],
        plate_decision=lambda _track_id: decision,
    )

    assert expected in labels
