from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import cv2
import pytest

from plate_pipeline.config import (
    AggregationConfig,
    AppConfig,
    CharactersConfig,
    ModelsConfig,
    ObjectConfig,
    PlateConfig,
    RuntimeConfig,
    TrackerConfig,
    load_config,
)
from plate_pipeline.models import (
    EXPECTED_CHARACTER_CLASSES,
    EXPECTED_OBJECT_CLASSES,
    EXPECTED_PLATE_CLASSES,
    LoadedModelInfo,
)
from plate_pipeline.pipeline import VideoPlatePipeline
from plate_pipeline.schemas import BoundingBox, OCRObservation, PlateDetection, TrackDetection


class FakeModels:
    def __init__(self, base: Path) -> None:
        self.object_model = object()
        self.infos = {
            "object": LoadedModelInfo(base / "object.pt", "a" * 64, EXPECTED_OBJECT_CLASSES),
            "plate": LoadedModelInfo(base / "plate.pt", "b" * 64, EXPECTED_PLATE_CLASSES),
            "characters": LoadedModelInfo(
                base / "characters.pt", "c" * 64, EXPECTED_CHARACTER_CLASSES
            ),
        }


class FakeTracker:
    def __init__(self, *args, **kwargs) -> None:
        self.reset_count = 0

    def reset(self) -> None:
        self.reset_count += 1

    def update(self, frame, *, frame_index: int, timestamp_seconds: float):
        return [
            TrackDetection(
                track_id=17,
                class_id=3,
                class_name="car",
                confidence=0.9,
                bbox=BoundingBox(8, 8, frame.shape[1] - 8, frame.shape[0] - 8),
                frame_index=frame_index,
                timestamp_seconds=timestamp_seconds,
            )
        ]

    def stable_class(self, track_id: int):
        return "car", 1.0


class FakePlateReader:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def read(self, frame, tracks, **kwargs):
        track = tracks[0]
        observation = OCRObservation(
                track_id=track.track_id,
                frame_index=track.frame_index,
                timestamp_seconds=track.timestamp_seconds,
                raw_text="30F12345",
                normalized_text="30F12345",
                plate_confidence=0.95,
                mean_character_confidence=0.95,
                quality_score=1.0,
                vehicle_class="car",
                vehicle_class_confidence=0.9,
                plate_bbox=BoundingBox(35, 40, 70, 55),
                valid_format=True,
            )
        if callback := kwargs.get("on_vehicle_crop"):
            callback(track, frame[8:-8, 8:-8])
        if callback := kwargs.get("on_plate_crop"):
            callback(observation, frame[40:55, 35:70])
        return [observation]


class EmptyPlateReader(FakePlateReader):
    def read(self, frame, tracks, **kwargs):
        return []


class BatchAwarePlateReader(FakePlateReader):
    def __init__(self) -> None:
        self.frame_batches: list[list[int]] = []

    def read_many(self, frames, tracks_by_frame, **kwargs):
        self.frame_batches.append(
            [int(tracks[0].frame_index) for tracks in tracks_by_frame]
        )
        return [
            self.read(frame, tracks, **kwargs)
            for frame, tracks in zip(frames, tracks_by_frame, strict=True)
        ]


class FakePlateOnlyReader(FakePlateReader):
    def read(self, frame, tracks):
        raise AssertionError("OCR path must not run in plate-only mode")

    def detect(self, frame, tracks, **kwargs):
        track = tracks[0]
        observation = PlateDetection(
                track_id=track.track_id,
                frame_index=track.frame_index,
                timestamp_seconds=track.timestamp_seconds,
                confidence=0.8,
                vehicle_class=track.class_name,
                vehicle_class_confidence=track.confidence,
                plate_bbox=BoundingBox(35, 40, 70, 55),
            )
        if callback := kwargs.get("on_vehicle_crop"):
            callback(track, frame[8:-8, 8:-8])
        if callback := kwargs.get("on_plate_crop"):
            callback(observation, frame[40:55, 35:70])
        return [observation]


class InterruptingTracker(FakeTracker):
    def update(self, frame, *, frame_index: int, timestamp_seconds: float):
        raise KeyboardInterrupt


def make_config(tmp_path: Path) -> AppConfig:
    tracker_path = tmp_path / "botsort.yaml"
    tracker_path.write_text(
        "tracker_type: botsort\n"
        "gmc_method: sparseOptFlow\n"
        "proximity_thresh: 0.5\n"
        "appearance_thresh: 0.8\n"
        "with_reid: true\n"
        "model: auto\n",
        encoding="utf-8",
    )
    return AppConfig(
        config_path=tmp_path / "config.yaml",
        models=ModelsConfig(
            object=tmp_path / "object.pt",
            plate=tmp_path / "plate.pt",
            characters=tmp_path / "characters.pt",
        ),
        tracker=TrackerConfig(config=tracker_path),
        runtime=RuntimeConfig(),
        object=ObjectConfig(),
        plate=PlateConfig(),
        characters=CharactersConfig(),
        aggregation=AggregationConfig(),
    )


def test_fake_end_to_end_writes_only_mp4_and_planned_json(
    make_video, tmp_path: Path
) -> None:
    source = make_video(frames=3)
    output_root = tmp_path / "runs"
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=FakePlateReader,
    )

    result = pipeline.run(source, output_root, save_video=True)

    assert result.summary.unique_plates == 1
    assert result.summary.accepted == 1
    assert result.summary.uncertain == 0
    assert result.plates[0].id == 17
    assert result.plates[0].text == "30F12345"
    assert result.plates[0].appearances[0].start_frame == 0
    assert result.plates[0].appearances[0].end_frame == 2
    assert result.run.annotated_video == Path("annotated.mp4")
    assert pipeline.last_run_directory is not None
    created = sorted(path.name for path in pipeline.last_run_directory.iterdir())
    assert created == ["annotated.mp4", "results.json"]

    payload = json.loads((pipeline.last_run_directory / "results.json").read_text("utf-8"))
    assert isinstance(payload, list)
    assert len(payload) == 1
    item = payload[0]
    assert set(item) == {
        "object_id", "class", "note", "color", "start_time_ms", "detect_time_ms",
        "end_time_ms", "thumbnail", "detections",
    }
    assert item["object_id"] == 17
    assert item["class"] == "car"
    assert item["note"] == "30F12345"
    assert item["color"] == "#46DC46"
    assert item["start_time_ms"] == 0
    assert item["end_time_ms"] == 200
    assert len(item["detections"]) == 3
    assert item["detections"][0]["time_ms"] == 0
    assert item["detections"][0]["conf"] == pytest.approx(0.9, rel=0.01)
    assert "bbox" in item["detections"][0]

    capture = cv2.VideoCapture(str(pipeline.last_run_directory / "annotated.mp4"))
    decoded = 0
    while capture.read()[0]:
        decoded += 1
    capture.release()
    assert decoded == 3


def test_default_skips_pass2_video_and_writes_only_results_json(
    make_video, tmp_path: Path
) -> None:
    source = make_video(frames=3)
    output_root = tmp_path / "runs"
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=FakePlateReader,
    )

    result = pipeline.run(source, output_root)

    assert result.summary.unique_plates == 1
    assert result.run.annotated_video is None
    assert pipeline.last_run_directory is not None
    created = sorted(path.name for path in pipeline.last_run_directory.iterdir())
    assert created == ["results.json"]


def test_no_plate_still_produces_empty_valid_result(make_video, tmp_path: Path) -> None:
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=EmptyPlateReader,
    )

    result = pipeline.run(make_video(frames=1), tmp_path / "runs")

    assert len(result.plates) == 1
    assert result.plates[0].status == "unknown"
    assert result.summary.unique_plates == 0
    assert result.summary.uncertain == 1
    assert result.run.annotated_video is None
    assert pipeline.last_run_directory is not None
    assert sorted(path.name for path in pipeline.last_run_directory.iterdir()) == [
        "results.json",
    ]


def test_video_pipeline_flushes_cross_frame_microbatches_in_order(
    make_video, tmp_path: Path
) -> None:
    config = make_config(tmp_path)
    config = replace(
        config,
        runtime=replace(config.runtime, microbatch_frames=2),
    )
    reader = BatchAwarePlateReader()
    pipeline = VideoPlatePipeline(
        config,
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=lambda *args, **kwargs: reader,
    )

    result = pipeline.run(make_video(frames=5), tmp_path / "runs")

    assert reader.frame_batches == [[0, 1], [2, 3], [4]]
    assert result.run.frames_processed == 5
    assert [d.frame_index for d in result.plates[0].detections] == [0, 1, 2, 3, 4]


def test_profile_is_opt_in_sidecar_and_keeps_result_payload_unchanged(
    make_video, tmp_path: Path
) -> None:
    config = make_config(tmp_path)
    config = replace(
        config,
        runtime=replace(
            config.runtime,
            profile=True,
            prefetch_frames=2,
            microbatch_frames=2,
        ),
    )
    pipeline = VideoPlatePipeline(
        config,
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=FakePlateReader,
    )

    pipeline.run(make_video(frames=3), tmp_path / "runs")

    assert pipeline.last_run_directory is not None
    assert pipeline.last_profile is not None
    assert pipeline.last_profile["frames_processed"] == 3
    assert pipeline.last_profile["microbatch_flushes"] == 2
    assert pipeline.last_profile["effective_fps"] >= 0
    assert "object_track" in pipeline.last_profile["stages"]
    assert pipeline.last_profile["models"]["object"]["calls"] == 3
    assert pipeline.last_profile["models"]["object"]["images"] == 3
    assert pipeline.last_profile["models"]["object"]["includes_tracking"] is True
    assert sorted(path.name for path in pipeline.last_run_directory.iterdir()) == [
        "performance.json",
        "results.json",
    ]
    payload = json.loads(
        (pipeline.last_run_directory / "results.json").read_text("utf-8")
    )
    assert isinstance(payload, list)


def test_video_pipeline_saves_vehicle_and_plate_crops(make_video, tmp_path: Path) -> None:
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=FakePlateReader,
    )

    pipeline.run(make_video(frames=2), tmp_path / "runs", save_crops=True)

    assert pipeline.last_run_directory is not None
    crops = pipeline.last_run_directory / "crops"
    assert sorted(path.name for path in crops.iterdir()) == [
        "vehicle_track_0017.jpg",
    ]
    assert cv2.imread(str(crops / "vehicle_track_0017.jpg")).shape[:2] == (48, 80)


def test_plate_only_mode_skips_ocr_and_emits_detected_track(make_video, tmp_path: Path) -> None:
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=FakeTracker,
        plate_reader_factory=FakePlateOnlyReader,
    )

    result = pipeline.run(
        make_video(frames=2),
        tmp_path / "runs",
        detect_plates_only=True,
    )

    assert len(result.plates) == 1
    assert result.plates[0].text == "DETECTED"
    assert result.plates[0].observation_count == 2
    assert result.plates[0].confidence == pytest.approx(0.8)
    payload = json.loads((pipeline.last_run_directory / "results.json").read_text())
    assert payload[0]["note"] == "DETECTED"


def test_interrupt_removes_partial_run_directory(make_video, tmp_path: Path) -> None:
    output_root = tmp_path / "runs"
    pipeline = VideoPlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeModels(tmp_path),
        tracker_factory=InterruptingTracker,
        plate_reader_factory=EmptyPlateReader,
    )

    with pytest.raises(KeyboardInterrupt):
        pipeline.run(make_video(frames=2), output_root)

    assert pipeline.last_run_directory is None
    assert output_root.is_dir()
    assert list(output_root.iterdir()) == []


@pytest.mark.slow
def test_real_models_one_frame_when_object_checkpoint_exists(
    make_video, tmp_path: Path
) -> None:
    project_root = Path(__file__).resolve().parents[1]
    config = load_config(project_root / "configs" / "default.yaml")
    if config.missing_model_paths():
        pytest.skip("one or more real checkpoints are not available")

    pipeline = VideoPlatePipeline(config)
    result = pipeline.run(make_video(frames=1), tmp_path / "real-runs")

    assert result.run.frames_processed == 1
    assert pipeline.last_run_directory is not None
