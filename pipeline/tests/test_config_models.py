from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from plate_pipeline.config import ConfigError, load_config
from plate_pipeline.models import (
    EXPECTED_CHARACTER_CLASSES,
    EXPECTED_OBB_PLATE_CLASSES,
    EXPECTED_OBJECT_CLASSES,
    EXPECTED_PLATE_CLASSES,
    ModelContractError,
    YoloModelBundle,
    ordered_model_names,
    validate_model_contract,
)
from plate_pipeline.schemas import (
    AppearanceResult,
    ModelMetadata,
    PlateResult,
    RunMetadata,
    RunResult,
    RunSummary,
    VideoMetadata,
)
from plate_pipeline.tracking import TrackerConfigError, validate_tracker_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeModel:
    def __init__(self, names: tuple[str, ...], task: str = "detect") -> None:
        self.names = {index: name for index, name in enumerate(names)}
        self.task = task


def test_default_config_resolves_paths_relative_to_yaml() -> None:
    config_path = PROJECT_ROOT / "configs" / "default.yaml"
    config = load_config(config_path)

    assert config.config_path == config_path.resolve()
    assert config.models.object == (
        PROJECT_ROOT.parent
        / "weights"
        / "object"
        / "pt"
        / "object__yolo26l__coco80_1280p.pt"
    ).resolve()
    assert config.models.plate == (
        PROJECT_ROOT.parent
        / "weights"
        / "plate"
        / "pt"
        / "plate__yolo11s_obb__licenseplates_bsd_bsv_320p.pt"
    ).resolve()
    assert config.models.characters == (
        PROJECT_ROOT.parent
        / "weights"
        / "character"
        / "pt"
        / "character__yolo11l__plate_char_b16.pt"
    ).resolve()
    assert config.tracker.config == (
        PROJECT_ROOT / "configs" / "botsort_portable.yaml"
    ).resolve()
    assert config.runtime.device == "0"
    assert config.runtime.save_video is False
    assert config.runtime.precision == "fp16"
    assert config.runtime.prefetch_frames == 8
    assert config.runtime.microbatch_frames == 4
    assert config.object.max_det == 300
    assert config.plate.scan_every_n_frames == 1
    assert config.plate.imgsz == 320
    assert config.plate.batch_size == 8
    assert config.plate.rect is False
    assert config.characters.batch_size == 8
    assert config.characters.rect is False
    assert config.aggregation.min_character_confidence == pytest.approx(0.35)
    config.validate_files(require_models=False)


def test_config_rejects_invalid_numeric_value_and_unknown_key(tmp_path: Path) -> None:
    invalid_value = tmp_path / "invalid-value.yaml"
    invalid_value.write_text(
        """
models: {object: object.pt, plate: plate.pt, characters: characters.pt}
runtime: {frame_stride: 0}
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="frame_stride"):
        load_config(invalid_value)

    unknown_key = tmp_path / "unknown-key.yaml"
    unknown_key.write_text(
        """
models: {object: object.pt, plate: plate.pt, characters: characters.pt}
plate: {confidence: 0.5}
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="Unknown key.*confidence"):
        load_config(unknown_key)


@pytest.mark.parametrize(
    ("runtime", "message"),
    [
        ("{precision: int8}", "precision"),
        ("{prefetch_frames: -1}", "prefetch_frames"),
        ("{microbatch_frames: 0}", "microbatch_frames"),
        ("{profile: 1}", "profile"),
    ],
)
def test_config_rejects_invalid_gpu_runtime_values(
    tmp_path: Path, runtime: str, message: str
) -> None:
    path = tmp_path / "invalid-gpu-runtime.yaml"
    path.write_text(
        "models: {object: object.pt, plate: plate.pt, characters: characters.pt}\n"
        f"runtime: {runtime}\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_config_file_validation_is_explicit_and_checkpoint_independent(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    tracker_path = tmp_path / "tracker.yaml"
    tracker_path.write_text("tracker_type: botsort\n", encoding="utf-8")
    config_path.write_text(
        """
models: {object: object.pt, plate: plate.pt, characters: characters.pt}
tracker: {config: tracker.yaml}
""",
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert len(config.missing_model_paths()) == 3
    config.validate_files(require_models=False)
    with pytest.raises(FileNotFoundError, match="object.pt"):
        config.validate_files()


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("object", EXPECTED_OBJECT_CLASSES),
        ("plate", EXPECTED_PLATE_CLASSES),
        ("characters", EXPECTED_CHARACTER_CLASSES),
    ],
)
def test_model_contract_accepts_exact_detect_class_order(
    role: str, expected: tuple[str, ...]
) -> None:
    model = FakeModel(expected)
    assert validate_model_contract(model, role) == expected
    assert ordered_model_names(model) == expected


def test_plate_contract_accepts_huggingface_class_name() -> None:
    assert validate_model_contract(FakeModel(("License_Plate",)), "plate") == (
        "License_Plate",
    )


def test_plate_contract_accepts_bsd_bsv_obb_model() -> None:
    model = FakeModel(EXPECTED_OBB_PLATE_CLASSES, task="obb")

    assert validate_model_contract(model, "plate") == EXPECTED_OBB_PLATE_CLASSES


def test_model_bundle_passes_explicit_obb_task_for_plate_engine(tmp_path: Path) -> None:
    object_path = tmp_path / "object.engine"
    plate_path = tmp_path / "plate_model_obb.engine"
    characters_path = tmp_path / "characters.engine"
    for path in (object_path, plate_path, characters_path):
        path.write_bytes(path.name.encode("ascii"))

    calls: list[tuple[str, str | None]] = []

    class FakeYolo:
        def __init__(self, path: str, task: str | None = None) -> None:
            calls.append((Path(path).name, task))
            self.task = task
            if "object" in path:
                classes = EXPECTED_OBJECT_CLASSES
            elif "characters" in path:
                classes = EXPECTED_CHARACTER_CLASSES
            else:
                classes = EXPECTED_OBB_PLATE_CLASSES
            self.names = {index: name for index, name in enumerate(classes)}

    config = SimpleNamespace(
        models=SimpleNamespace(
            object=object_path,
            plate=plate_path,
            characters=characters_path,
        ),
        runtime=SimpleNamespace(half=True),
    )

    bundle = YoloModelBundle.load(config, yolo_class=FakeYolo)

    assert bundle.half is True
    assert calls == [
        ("object.engine", "detect"),
        ("plate_model_obb.engine", "obb"),
        ("characters.engine", "detect"),
    ]


@pytest.mark.parametrize(
    ("names", "task"),
    [
        (EXPECTED_OBB_PLATE_CLASSES, "detect"),
        (EXPECTED_PLATE_CLASSES, "obb"),
        (("BSV", "BSD"), "obb"),
    ],
)
def test_plate_contract_rejects_mismatched_task_and_classes(
    names: tuple[str, ...], task: str
) -> None:
    with pytest.raises(ModelContractError, match="contract is incompatible"):
        validate_model_contract(FakeModel(names, task=task), "plate")


def test_model_contract_rejects_task_or_class_mismatch() -> None:
    with pytest.raises(ModelContractError, match="detect model"):
        validate_model_contract(FakeModel(EXPECTED_OBJECT_CLASSES, task="segment"), "object")
    with pytest.raises(ModelContractError, match="contract is incompatible"):
        validate_model_contract(FakeModel(tuple(reversed(EXPECTED_PLATE_CLASSES))), "object")


def test_run_result_serializes_planned_json_shape_and_timestamp() -> None:
    appearance = AppearanceResult(
        start_frame=120,
        end_frame=185,
        start_seconds=12.0,
        end_seconds=18.5,
        first_read_frame=128,
        best_frame=151,
        track_ids=[17],
    )
    result = RunResult(
        run=RunMetadata(
            source_video=Path("samples/input.mp4"),
            annotated_video="annotated.mp4",
            device="cpu",
            frames_processed=759,
            elapsed_seconds=900.0,
            video=VideoMetadata(1280, 720, 10.0, 75.9),
        ),
        models={
            "object": ModelMetadata("object.pt", "abc", list(EXPECTED_OBJECT_CLASSES))
        },
        summary=RunSummary(unique_plates=1, accepted=1, uncertain=0),
        plates=[
            PlateResult(
                id=17,
                text="30F12345",
                status="accepted",
                confidence=0.91,
                vehicle_class="car",
                observation_count=8,
                appearances=[appearance],
            )
        ],
    )

    payload = result.to_dict()

    assert payload["schema_version"] == "1.0"
    assert payload["run"]["source_video"] == "samples/input.mp4"
    assert payload["plates"][0]["id"] == 17
    assert payload["plates"][0]["appearances"][0]["start_time"] == "00:00:12.000"
    assert payload["plates"][0]["appearances"][0]["end_time"] == "00:00:18.500"


def test_portable_tracker_yaml_constructs_real_ultralytics_botsort() -> None:
    from ultralytics.trackers.bot_sort import BOTSORT
    from ultralytics.utils import IterableSimpleNamespace

    values = validate_tracker_config(PROJECT_ROOT / "configs" / "botsort_portable.yaml")
    tracker = BOTSORT(IterableSimpleNamespace(**values))

    assert tracker.gmc.method == "sparseOptFlow"
    assert tracker.proximity_thresh == pytest.approx(0.5)
    assert tracker.appearance_thresh == pytest.approx(0.8)


def test_tracker_contract_rejects_missing_required_thresholds(
    tmp_path: Path,
) -> None:
    invalid = tmp_path / "tracker.yaml"
    invalid.write_text(
        "tracker_type: botsort\ngmc_method: sparseOptFlow\nwith_reid: not_a_bool\nmodel: auto\n",
        encoding="utf-8",
    )
    with pytest.raises(TrackerConfigError, match="with_reid"):
        validate_tracker_config(invalid)

    invalid.write_text(
        "tracker_type: botsort\ngmc_method: sparseOptFlow\nproximity_thresh: 0.5\n"
        "appearance_thresh: 0.8\nwith_reid: false\nmodel: auto\n",
        encoding="utf-8",
    )
    with pytest.raises(TrackerConfigError, match="must be enabled"):
        validate_tracker_config(invalid)

    invalid.write_text(
        "tracker_type: botsort\ngmc_method: sparseOptFlow\nwith_reid: true\nmodel: auto\n",
        encoding="utf-8",
    )
    with pytest.raises(TrackerConfigError, match="proximity_thresh"):
        validate_tracker_config(invalid)


def test_crop_inference_is_chunked_to_bound_cpu_memory() -> None:
    class EmptyPredictModel:
        names = {0: "plate"}

        def __init__(self) -> None:
            self.batch_sizes: list[int] = []

        def predict(self, *, source, **kwargs):
            self.batch_sizes.append(len(source))
            return [SimpleNamespace(boxes=None, names=self.names) for _ in source]

    model = EmptyPredictModel()
    bundle = YoloModelBundle(
        object_model=None,
        plate_model=model,
        character_model=model,
        infos={},
    )
    settings = SimpleNamespace(imgsz=640, conf=0.25, iou=0.5)
    crops = [np.zeros((8, 24, 3), dtype=np.uint8) for _ in range(35)]

    results = bundle.predict_plates(crops, settings, device="cpu")

    assert len(results) == 35
    assert model.batch_sizes == [16, 16, 3]


def test_crop_inference_forwards_fp16_rect_and_configured_batch_size() -> None:
    class CapturePredictModel:
        names = {0: "plate"}

        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def predict(self, **kwargs):
            self.calls.append(kwargs)
            source = kwargs["source"]
            return [SimpleNamespace(boxes=None, names=self.names) for _ in source]

    model = CapturePredictModel()
    bundle = YoloModelBundle(
        object_model=None,
        plate_model=model,
        character_model=model,
        infos={},
        half=True,
    )
    settings = SimpleNamespace(
        imgsz=640,
        conf=0.25,
        iou=0.5,
        batch_size=2,
        rect=False,
    )
    crops = [np.zeros((8, 24, 3), dtype=np.uint8) for _ in range(3)]

    results = bundle.predict_plates(crops, settings, device="0")

    assert len(results) == 3
    assert [len(call["source"]) for call in model.calls] == [2, 1]
    assert all(call["quantize"] == 16 for call in model.calls)
    assert all(call["rect"] is False for call in model.calls)


def test_plate_crop_inference_reads_obb_corners_and_builds_axis_aligned_bbox() -> None:
    class ObbPredictModel:
        names = {0: "BSD", 1: "BSV"}

        def predict(self, *, source, **kwargs):
            obb = SimpleNamespace(
                xyxyxyxy=np.asarray(
                    [[[80.0, 40.0], [76.0, 20.0], [16.0, 32.0], [20.0, 52.0]]],
                    dtype=np.float32,
                ),
                conf=np.asarray([0.93], dtype=np.float32),
                cls=np.asarray([0.0], dtype=np.float32),
            )
            return [SimpleNamespace(boxes=None, obb=obb, names=self.names) for _ in source]

    model = ObbPredictModel()
    bundle = YoloModelBundle(
        object_model=None,
        plate_model=model,
        character_model=None,
        infos={},
    )
    settings = SimpleNamespace(imgsz=320, conf=0.25, iou=0.5)

    result = bundle.predict_plates(
        [np.zeros((80, 100, 3), dtype=np.uint8)], settings, device="cpu"
    )[0][0]

    assert result.class_id == 0
    assert result.class_name == "BSD"
    assert result.confidence == pytest.approx(0.93)
    assert result.bbox.to_xyxy() == pytest.approx((16.0, 20.0, 80.0, 52.0))
    np.testing.assert_allclose(
        result.corners,
        ((80.0, 40.0), (76.0, 20.0), (16.0, 32.0), (20.0, 52.0)),
    )


def test_crop_inference_retries_cuda_oom_with_smaller_batches() -> None:
    class OomThenPredictModel:
        names = {0: "plate"}

        def __init__(self) -> None:
            self.batch_sizes: list[int] = []

        def predict(self, *, source, **kwargs):
            self.batch_sizes.append(len(source))
            if len(source) > 2:
                raise RuntimeError("CUDA out of memory")
            return [SimpleNamespace(boxes=None, names=self.names) for _ in source]

    model = OomThenPredictModel()
    bundle = YoloModelBundle(
        object_model=None,
        plate_model=model,
        character_model=model,
        infos={},
    )
    settings = SimpleNamespace(
        imgsz=640,
        conf=0.25,
        iou=0.5,
        batch_size=4,
        rect=False,
    )
    crops = [np.zeros((8, 24, 3), dtype=np.uint8) for _ in range(4)]

    with pytest.warns(RuntimeWarning, match="batch_size=2"):
        results = bundle.predict_plates(crops, settings, device="0")

    assert len(results) == 4
    assert model.batch_sizes == [4, 2, 2]
