from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from plate_pipeline.config import (
    AggregationConfig,
    AppConfig,
    CharactersConfig,
    ModelsConfig,
    ObjectConfig,
    PlateConfig,
    RuntimeConfig,
    TrackerConfig,
)
from plate_pipeline.image import ImagePlatePipeline
from plate_pipeline.models import (
    EXPECTED_CHARACTER_CLASSES,
    EXPECTED_OBJECT_CLASSES,
    EXPECTED_PLATE_CLASSES,
    LoadedModelInfo,
    RawDetection,
)
from plate_pipeline.schemas import BoundingBox, OCRObservation


class FakeImageModels:
    def __init__(self, base: Path) -> None:
        self.infos = {
            "object": LoadedModelInfo(base / "object.pt", "a" * 64, EXPECTED_OBJECT_CLASSES),
            "plate": LoadedModelInfo(base / "plate.pt", "b" * 64, EXPECTED_PLATE_CLASSES),
            "characters": LoadedModelInfo(
                base / "characters.pt", "c" * 64, EXPECTED_CHARACTER_CLASSES
            ),
        }

    def predict_objects(self, images, settings, *, device):
        assert len(images) == 1
        return [[RawDetection(BoundingBox(8, 8, 72, 72), 0.9, 3, "car")]]


class FakeImagePlateReader:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def read(self, image, tracks, **kwargs):
        track = tracks[0]
        observation = OCRObservation(
                track_id=track.track_id,
                frame_index=0,
                timestamp_seconds=0.0,
                raw_text="30F12345",
                normalized_text="30F12345",
                plate_confidence=0.95,
                mean_character_confidence=0.95,
                quality_score=1.0,
                vehicle_class="car",
                vehicle_class_confidence=0.9,
                plate_bbox=BoundingBox(25, 40, 55, 50),
                valid_format=True,
        )
        on_vehicle_crop = kwargs.get("on_vehicle_crop")
        if on_vehicle_crop is not None:
            on_vehicle_crop(track, image[8:72, 8:72])
        on_plate_crop = kwargs.get("on_plate_crop")
        if on_plate_crop is not None:
            on_plate_crop(observation, image[40:50, 25:55])
        return [observation]


def make_config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        config_path=tmp_path / "config.yaml",
        models=ModelsConfig(
            object=tmp_path / "object.pt",
            plate=tmp_path / "plate.pt",
            characters=tmp_path / "characters.pt",
        ),
        tracker=TrackerConfig(config=tmp_path / "unused-tracker.yaml"),
        runtime=RuntimeConfig(),
        object=ObjectConfig(),
        plate=PlateConfig(),
        characters=CharactersConfig(),
        aggregation=AggregationConfig(),
    )


def test_image_pipeline_runs_all_stages_and_writes_outputs(tmp_path: Path) -> None:
    source = tmp_path / "vehicle.jpg"
    assert cv2.imwrite(str(source), np.full((80, 100, 3), 255, dtype=np.uint8))
    pipeline = ImagePlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeImageModels(tmp_path),
        plate_reader_factory=FakeImagePlateReader,
    )

    result = pipeline.run(source, tmp_path / "runs")

    assert len(result["objects"]) == 1
    assert result["objects"][0]["class"] == "car"
    assert result["plates"][0]["text"] == "30F12345"
    assert pipeline.last_run_directory is not None
    assert sorted(path.name for path in pipeline.last_run_directory.iterdir()) == [
        "annotated.jpg",
        "results.json",
    ]
    saved = json.loads((pipeline.last_run_directory / "results.json").read_text("utf-8"))
    assert saved["annotated_image"] == "annotated.jpg"
    assert set(saved["models"]) == {"object", "plate", "characters"}


def test_image_pipeline_optionally_saves_model_crops(tmp_path: Path) -> None:
    source = tmp_path / "vehicle.jpg"
    assert cv2.imwrite(str(source), np.full((80, 100, 3), 255, dtype=np.uint8))
    pipeline = ImagePlatePipeline(
        make_config(tmp_path),
        model_bundle=FakeImageModels(tmp_path),
        plate_reader_factory=FakeImagePlateReader,
    )

    pipeline.run(source, tmp_path / "runs", save_crops=True)

    assert pipeline.last_run_directory is not None
    crops = pipeline.last_run_directory / "crops"
    assert sorted(path.name for path in crops.iterdir()) == [
        "vehicle_track_001.jpg",
    ]
    assert cv2.imread(str(crops / "vehicle_track_001.jpg")).shape[:2] == (64, 64)
