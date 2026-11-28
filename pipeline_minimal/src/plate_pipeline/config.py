"""Đọc YAML và gom các tham số cần thiết vào một object nhỏ."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class Config:
    object_model: Path
    plate_model: Path
    character_model: Path
    tracker: Path
    device: str
    half: bool
    object: dict[str, Any]
    plate: dict[str, Any]
    characters: dict[str, Any]
    min_character_confidence: float
    min_track_duration_seconds: float


def load_config(path: str | Path) -> Config:
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Config not found: {path}")

    with path.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    if not isinstance(data, dict):
        raise ValueError("Config must be a YAML mapping")

    def resolve(value: str) -> Path:
        result = Path(value).expanduser()
        return (path.parent / result).resolve() if not result.is_absolute() else result

    models = data.get("models", {})
    runtime = data.get("runtime", {})
    aggregation = data.get("aggregation", {})
    try:
        config = Config(
            object_model=resolve(models["object"]),
            plate_model=resolve(models["plate"]),
            character_model=resolve(models["characters"]),
            tracker=resolve(data.get("tracker", {}).get("config", "botsort.yaml")),
            device=str(runtime.get("device", "cpu")),
            half=runtime.get("precision", "fp32") == "fp16",
            object=data.get("object", {}),
            plate=data.get("plate", {}),
            characters=data.get("characters", {}),
            min_character_confidence=float(
                aggregation.get("min_character_confidence", 0.35)
            ),
            min_track_duration_seconds=float(
                aggregation.get("min_track_duration_seconds", 0.0)
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid config: {error}") from error

    missing = [
        item
        for item in (
            config.object_model,
            config.plate_model,
            config.character_model,
            config.tracker,
        )
        if not item.is_file()
    ]
    if missing:
        raise FileNotFoundError("Missing runtime file: " + ", ".join(map(str, missing)))
    if not 0 <= config.min_character_confidence <= 1:
        raise ValueError("min_character_confidence must be in [0, 1]")
    return config


__all__ = ["Config", "load_config"]
