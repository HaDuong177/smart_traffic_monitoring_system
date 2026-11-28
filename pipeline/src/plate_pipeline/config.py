"""Typed YAML configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from pathlib import Path
from typing import Any, Mapping

import yaml


class ConfigError(ValueError):
    """Raised when a configuration file has an invalid shape or value."""


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{label} must be a YAML mapping")
    return dict(value)


def _section(root: Mapping[str, Any], name: str) -> dict[str, Any]:
    return _require_mapping(root.get(name, {}), f"section '{name}'")


def _reject_unknown(
    values: Mapping[str, Any], allowed: set[str], label: str
) -> None:
    unknown = sorted(set(values) - allowed)
    if unknown:
        raise ConfigError(f"Unknown key(s) in {label}: {', '.join(unknown)}")


def _require_int(name: str, value: Any, *, minimum: int = 1) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{name} must be an integer >= {minimum}")


def _require_number(
    name: str,
    value: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} must be a number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ConfigError(f"{name} must be finite")
    if minimum is not None and numeric < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    if maximum is not None and numeric > maximum:
        raise ConfigError(f"{name} must be <= {maximum}")


def _require_probability(name: str, value: Any) -> None:
    _require_number(name, value, minimum=0.0, maximum=1.0)


def _resolve_path(raw_path: Any, base_dir: Path, label: str) -> Path:
    if not isinstance(raw_path, (str, Path)) or not str(raw_path).strip():
        raise ConfigError(f"{label} must be a non-empty path")
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve(strict=False)


@dataclass(frozen=True, slots=True)
class ModelsConfig:
    object: Path
    plate: Path
    characters: Path

    @property
    def character(self) -> Path:
        """Compatibility alias for callers using the singular role name."""

        return self.characters


@dataclass(frozen=True, slots=True)
class TrackerConfig:
    config: Path


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    device: str = "cpu"
    frame_stride: int = 1
    save_video: bool = False
    precision: str = "fp32"
    prefetch_frames: int = 0
    microbatch_frames: int = 1
    profile: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.device, str) or not self.device.strip():
            raise ConfigError("runtime.device must be a non-empty string")
        _require_int("runtime.frame_stride", self.frame_stride)
        if not isinstance(self.save_video, bool):
            raise ConfigError("runtime.save_video must be a boolean")
        if self.precision not in {"fp32", "fp16"}:
            raise ConfigError("runtime.precision must be either 'fp32' or 'fp16'")
        _require_int("runtime.prefetch_frames", self.prefetch_frames, minimum=0)
        _require_int("runtime.microbatch_frames", self.microbatch_frames)
        if not isinstance(self.profile, bool):
            raise ConfigError("runtime.profile must be a boolean")

    @property
    def half(self) -> bool:
        """Whether Ultralytics inference should use FP16 tensors."""

        return self.precision == "fp16"


@dataclass(frozen=True, slots=True)
class ObjectConfig:
    imgsz: int = 640
    conf: float = 0.10
    iou: float = 0.70
    max_det: int = 300

    def __post_init__(self) -> None:
        _require_int("object.imgsz", self.imgsz)
        _require_probability("object.conf", self.conf)
        _require_probability("object.iou", self.iou)
        _require_int("object.max_det", self.max_det)


@dataclass(frozen=True, slots=True)
class PlateConfig:
    imgsz: int = 640
    conf: float = 0.25
    iou: float = 0.50
    vehicle_padding: float = 0.10
    plate_padding: float = 0.10
    scan_every_n_frames: int = 1
    min_width: int = 24
    min_height: int = 8
    batch_size: int = 16
    rect: bool = True

    def __post_init__(self) -> None:
        _require_int("plate.imgsz", self.imgsz)
        _require_probability("plate.conf", self.conf)
        _require_probability("plate.iou", self.iou)
        _require_probability("plate.vehicle_padding", self.vehicle_padding)
        _require_probability("plate.plate_padding", self.plate_padding)
        _require_int("plate.scan_every_n_frames", self.scan_every_n_frames)
        _require_int("plate.min_width", self.min_width)
        _require_int("plate.min_height", self.min_height)
        _require_int("plate.batch_size", self.batch_size)
        if not isinstance(self.rect, bool):
            raise ConfigError("plate.rect must be a boolean")


@dataclass(frozen=True, slots=True)
class CharactersConfig:
    imgsz: int = 640
    conf: float = 0.25
    iou: float = 0.50
    batch_size: int = 16
    rect: bool = True

    def __post_init__(self) -> None:
        _require_int("characters.imgsz", self.imgsz)
        _require_probability("characters.conf", self.conf)
        _require_probability("characters.iou", self.iou)
        _require_int("characters.batch_size", self.batch_size)
        if not isinstance(self.rect, bool):
            raise ConfigError("characters.rect must be a boolean")


@dataclass(frozen=True, slots=True)
class AggregationConfig:
    min_character_confidence: float = 0.35
    min_track_duration_seconds: float = 0.0

    def __post_init__(self) -> None:
        _require_probability(
            "aggregation.min_character_confidence", self.min_character_confidence
        )
        _require_number(
            "aggregation.min_track_duration_seconds",
            self.min_track_duration_seconds,
            minimum=0.0,
        )


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Complete immutable application configuration."""

    config_path: Path
    models: ModelsConfig
    tracker: TrackerConfig
    runtime: RuntimeConfig
    object: ObjectConfig
    plate: PlateConfig
    characters: CharactersConfig
    aggregation: AggregationConfig

    @classmethod
    def from_yaml(cls, path: str | Path) -> "AppConfig":
        return load_config(path)

    def with_device(self, device: str) -> "AppConfig":
        """Return a copy with the CLI device override applied and validated."""

        return replace(self, runtime=replace(self.runtime, device=device))

    @property
    def model_paths(self) -> tuple[Path, Path, Path]:
        return self.models.object, self.models.plate, self.models.characters

    def missing_model_paths(self) -> list[Path]:
        return [path for path in self.model_paths if not path.is_file()]

    def missing_detection_model_paths(self) -> list[Path]:
        """Models needed by object tracking plus plate-only detection."""

        return [
            path
            for path in (self.models.object, self.models.plate)
            if not path.is_file()
        ]

    def validate_files(
        self,
        *,
        require_models: bool = True,
        require_tracker: bool = True,
        require_characters: bool = True,
    ) -> None:
        """Fail fast for runtime assets, without making YAML loading stateful."""

        missing: list[Path] = []
        if require_models:
            missing.extend(
                self.missing_model_paths()
                if require_characters
                else self.missing_detection_model_paths()
            )
        if require_tracker and not self.tracker.config.is_file():
            missing.append(self.tracker.config)
        if missing:
            rendered = ", ".join(str(path) for path in missing)
            raise FileNotFoundError(f"Missing runtime file(s): {rendered}")


def load_config(path: str | Path) -> AppConfig:
    """Load YAML, resolve paths against that file, and validate all settings."""

    config_path = Path(path).expanduser().resolve(strict=False)
    if not config_path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    try:
        with config_path.open("r", encoding="utf-8") as stream:
            loaded = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {config_path}: {exc}") from exc

    root = _require_mapping(loaded, "configuration root")
    _reject_unknown(
        root,
        {"models", "tracker", "runtime", "object", "plate", "characters", "aggregation"},
        "configuration root",
    )
    base_dir = config_path.parent

    models_values = _section(root, "models")
    _reject_unknown(models_values, {"object", "plate", "characters"}, "models")
    missing_model_keys = sorted(
        {"object", "plate", "characters"} - set(models_values)
    )
    if missing_model_keys:
        raise ConfigError(
            "Missing model path(s): " + ", ".join(missing_model_keys)
        )
    models = ModelsConfig(
        object=_resolve_path(models_values["object"], base_dir, "models.object"),
        plate=_resolve_path(models_values["plate"], base_dir, "models.plate"),
        characters=_resolve_path(
            models_values["characters"], base_dir, "models.characters"
        ),
    )

    tracker_values = _section(root, "tracker")
    _reject_unknown(tracker_values, {"config"}, "tracker")
    tracker = TrackerConfig(
        config=_resolve_path(
            tracker_values.get("config", "botsort_portable.yaml"),
            base_dir,
            "tracker.config",
        )
    )

    runtime_values = _section(root, "runtime")
    _reject_unknown(
        runtime_values,
        {
            "device",
            "frame_stride",
            "save_video",
            "precision",
            "prefetch_frames",
            "microbatch_frames",
            "profile",
        },
        "runtime",
    )
    runtime = RuntimeConfig(**runtime_values)

    object_values = _section(root, "object")
    _reject_unknown(object_values, {"imgsz", "conf", "iou", "max_det"}, "object")
    object_config = ObjectConfig(**object_values)

    plate_values = _section(root, "plate")
    _reject_unknown(
        plate_values,
        {
            "imgsz",
            "conf",
            "iou",
            "vehicle_padding",
            "plate_padding",
            "scan_every_n_frames",
            "min_width",
            "min_height",
            "batch_size",
            "rect",
        },
        "plate",
    )
    plate = PlateConfig(**plate_values)

    character_values = _section(root, "characters")
    _reject_unknown(
        character_values,
        {"imgsz", "conf", "iou", "batch_size", "rect"},
        "characters",
    )
    characters = CharactersConfig(**character_values)

    aggregation_values = _section(root, "aggregation")
    _reject_unknown(
        aggregation_values,
        {"min_character_confidence", "min_track_duration_seconds"},
        "aggregation",
    )
    aggregation = AggregationConfig(**aggregation_values)

    return AppConfig(
        config_path=config_path,
        models=models,
        tracker=tracker,
        runtime=runtime,
        object=object_config,
        plate=plate,
        characters=characters,
        aggregation=aggregation,
    )


__all__ = [
    "AggregationConfig",
    "AppConfig",
    "CharactersConfig",
    "ConfigError",
    "ModelsConfig",
    "ObjectConfig",
    "PlateConfig",
    "RuntimeConfig",
    "TrackerConfig",
    "load_config",
]
