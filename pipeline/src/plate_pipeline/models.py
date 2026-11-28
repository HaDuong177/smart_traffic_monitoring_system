"""Ultralytics model loading, contract validation, and crop inference helpers."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import time
from typing import Any, Iterable, Sequence
import warnings

import numpy as np

from .schemas import BoundingBox, CharacterDetection


EXPECTED_OBJECT_CLASSES = (
    "person",
    "bicycle",
    "truck",
    "car",
    "motorcycle",
    "bus",
)
COCO_OBJECT_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
    "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
    "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)
ACCEPTED_OBJECT_CLASSES = {
    ("person", "bicycle", "truck", "car", "motorcycle", "bus"),
    ("person", "bicycle", "bus", "car", "motorcycle", "truck"),
    ("car", "motorcycle", "truck", "bus"),
    COCO_OBJECT_CLASSES,
}
EXPECTED_PLATE_CLASSES = ("plate",)
ACCEPTED_PLATE_CLASSES = {("plate",), ("License_Plate",)}
EXPECTED_OBB_PLATE_CLASSES = ("BSD", "BSV")
EXPECTED_CHARACTER_CLASSES = tuple("0123456789ABCDEFGHKLMNPRSTUVXYZ")
MAX_CROP_BATCH_SIZE = 16


class ModelContractError(ValueError):
    """Raised when a checkpoint is incompatible with this pipeline."""


@dataclass(frozen=True, slots=True)
class RawDetection:
    """A detector result in coordinates relative to its input image."""

    bbox: BoundingBox
    confidence: float
    class_id: int
    class_name: str
    corners: tuple[tuple[float, float], ...] | None = None


@dataclass(frozen=True, slots=True)
class LoadedModelInfo:
    """Reproducibility information for a loaded checkpoint."""

    path: Path
    digest: str
    classes: tuple[str, ...]


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Return the SHA-256 digest for *path* without loading it all into memory."""

    digest = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def ordered_model_names(model: Any) -> tuple[str, ...]:
    """Read a YOLO model's class names in numeric class-id order."""

    names = getattr(model, "names", None)
    if isinstance(names, dict):
        try:
            return tuple(str(names[index]) for index in sorted(names, key=int))
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelContractError("Model class names must use numeric ids") from exc
    if isinstance(names, (list, tuple)):
        return tuple(str(name) for name in names)
    raise ModelContractError("Model does not expose a valid class-name mapping")


def validate_model_contract(model: Any, role: str) -> tuple[str, ...]:
    """Validate task and exact class ordering for one of the three checkpoints."""

    expected_by_role = {
        "object": EXPECTED_OBJECT_CLASSES,
        "plate": EXPECTED_PLATE_CLASSES,
        "characters": EXPECTED_CHARACTER_CLASSES,
    }
    if role not in expected_by_role:
        raise ValueError(f"Unknown model role: {role}")

    actual = ordered_model_names(model)
    expected = expected_by_role[role]
    if role == "plate":
        task = getattr(model, "task", None)
        valid = (
            task == "detect" and actual in ACCEPTED_PLATE_CLASSES
        ) or (
            task == "obb" and actual == EXPECTED_OBB_PLATE_CLASSES
        )
    elif role == "object":
        task = getattr(model, "task", None)
        valid = actual in ACCEPTED_OBJECT_CLASSES or actual == expected
    else:
        task = getattr(model, "task", None)
        valid = actual == expected
    if role != "plate" and task != "detect":
        raise ModelContractError(
            f"{role} checkpoint must be a detect model, got task={task!r}"
        )
    if not valid:
        raise ModelContractError(
            f"{role} checkpoint contract is incompatible. "
            + (
                "Expected detect ['plate']/['License_Plate'] or "
                "obb ['BSD', 'BSV']"
                if role == "plate"
                else f"Expected detect {list(expected)}"
            )
            + f", got task={task!r}, classes={list(actual)}"
        )
    return actual


def _tensor_list(value: Any) -> list[Any]:
    """Convert a torch/numpy/list value to a plain list."""

    if value is None:
        return []
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "tolist"):
        return value.tolist()
    return list(value)


class YoloModelBundle:
    """Own the three YOLO models used by a pipeline run."""

    def __init__(
        self,
        *,
        object_model: Any,
        plate_model: Any,
        character_model: Any | None,
        infos: dict[str, LoadedModelInfo],
        half: bool = False,
    ) -> None:
        self.object_model = object_model
        self.plate_model = plate_model
        self.character_model = character_model
        self.infos = infos
        self.half = bool(half)
        self._inference_stats: dict[str, dict[str, Any]] = {}

    def reset_inference_stats(self) -> None:
        """Reset lightweight per-model counters for one pipeline run."""

        self._inference_stats.clear()

    def inference_stats(self) -> dict[str, dict[str, Any]]:
        """Return a detached snapshot suitable for performance.json."""

        return {
            role: {
                "calls": int(values["calls"]),
                "images": int(values["images"]),
                "wall_seconds": round(float(values["wall_seconds"]), 6),
                "batch_sizes": list(values["batch_sizes"]),
            }
            for role, values in self._inference_stats.items()
        }

    def _record_inference(self, role: str, batch_size: int, elapsed: float) -> None:
        stats = self._inference_stats.setdefault(
            role,
            {"calls": 0, "images": 0, "wall_seconds": 0.0, "batch_sizes": []},
        )
        stats["calls"] += 1
        stats["images"] += int(batch_size)
        stats["wall_seconds"] += float(elapsed)
        stats["batch_sizes"].append(int(batch_size))

    @classmethod
    def load(
        cls,
        config: Any,
        yolo_class: Any | None = None,
        *,
        load_characters: bool = True,
    ) -> "YoloModelBundle":
        """Load all checkpoints after checking that every path exists."""

        paths = {
            "object": Path(config.models.object),
            "plate": Path(config.models.plate),
        }
        if load_characters:
            paths["characters"] = Path(config.models.characters)
        missing = [str(path) for path in paths.values() if not path.is_file()]
        if missing:
            raise FileNotFoundError(
                "Missing checkpoint(s): " + ", ".join(missing)
            )

        if yolo_class is None:
            from ultralytics import YOLO

            yolo_class = YOLO

        loaded: dict[str, Any] = {}
        infos: dict[str, LoadedModelInfo] = {}
        for role, path in paths.items():
            # Ultralytics cannot infer an exported engine's task reliably and
            # otherwise defaults an OBB engine to ``detect``.  Our canonical
            # artifact name keeps this hint deterministic while .pt files can
            # continue to expose their embedded task metadata.
            if path.suffix.lower() == ".engine":
                task = (
                    "obb"
                    if role == "plate" and "obb" in path.stem.lower()
                    else "detect"
                )
                model = yolo_class(str(path), task=task)
            else:
                model = yolo_class(str(path))
            classes = validate_model_contract(model, role)
            loaded[role] = model
            infos[role] = LoadedModelInfo(
                path=path.resolve(),
                digest=file_sha256(path),
                classes=classes,
            )

        return cls(
            object_model=loaded["object"],
            plate_model=loaded["plate"],
            character_model=loaded.get("characters"),
            infos=infos,
            half=bool(getattr(config.runtime, "half", False)),
        )

    def predict_plates(
        self,
        crops: Sequence[np.ndarray],
        settings: Any,
        *,
        device: str,
    ) -> list[list[RawDetection]]:
        """Run the plate detector over all vehicle crops from a frame."""

        return self._predict(
            self.plate_model,
            crops,
            settings,
            device=device,
            role="plate",
            characters=False,
        )

    def predict_objects(
        self,
        images: Sequence[np.ndarray],
        settings: Any,
        *,
        device: str,
    ) -> list[list[RawDetection]]:
        """Run the object detector on full images.

        Video processing normally calls ``model.track`` instead.  A still image
        has no temporal state, so this small adapter makes the same object
        detector usable by the image pipeline.
        """

        detections = self._predict(
            self.object_model,
            images,
            settings,
            device=device,
            role="object",
            characters=False,
        )
        filtered = [
            [d for d in batch if getattr(d, "class_name", "") in {"bus", "car", "motorcycle", "truck"}]
            for batch in detections
        ]
        return filtered  # type: ignore[return-value]

    def predict_characters(
        self,
        crops: Sequence[np.ndarray],
        settings: Any,
        *,
        device: str,
    ) -> list[list[CharacterDetection]]:
        """Run character detection over plate crops from a frame."""

        if self.character_model is None:
            raise RuntimeError("character model is unavailable in plate-only mode")

        detections = self._predict(
            self.character_model,
            crops,
            settings,
            device=device,
            role="characters",
            characters=True,
        )
        return detections  # type: ignore[return-value]

    def _predict(
        self,
        model: Any,
        crops: Sequence[np.ndarray],
        settings: Any,
        *,
        device: str,
        role: str,
        characters: bool,
    ) -> list[list[RawDetection]] | list[list[CharacterDetection]]:
        if not crops:
            return []

        configured_batch_size = int(
            getattr(settings, "batch_size", MAX_CROP_BATCH_SIZE)
        )
        if configured_batch_size <= 0:
            raise ValueError("crop inference batch_size must be positive")

        output: list[list[Any]] = []
        start = 0
        effective_batch_size = configured_batch_size
        while start < len(crops):
            chunk_size = min(effective_batch_size, len(crops) - start)
            chunk = list(crops[start : start + chunk_size])
            predict_options: dict[str, Any] = {
                "source": chunk,
                "imgsz": int(settings.imgsz),
                "conf": float(settings.conf),
                "iou": float(settings.iou),
                "device": device,
                "quantize": 16 if self.half else None,
                "rect": bool(getattr(settings, "rect", False)),
                "verbose": False,
            }
            max_det = getattr(settings, "max_det", None)
            if max_det is not None:
                predict_options["max_det"] = int(max_det)
            inference_started = time.perf_counter()
            try:
                results = list(model.predict(**predict_options))
            except BaseException as exc:
                if not _is_cuda_out_of_memory(exc) or chunk_size <= 1:
                    raise
                effective_batch_size = max(1, chunk_size // 2)
                _release_cuda_cache()
                warnings.warn(
                    "CUDA ran out of memory during crop inference; retrying "
                    f"with batch_size={effective_batch_size}",
                    RuntimeWarning,
                    stacklevel=2,
                )
                continue
            self._record_inference(
                role,
                chunk_size,
                time.perf_counter() - inference_started,
            )
            if len(results) != len(chunk):
                raise RuntimeError(
                    "YOLO crop inference returned a different number of results"
                )
            for result in results:
                per_image: list[Any] = []
                names = getattr(result, "names", getattr(model, "names", {}))
                oriented_boxes = getattr(result, "obb", None) if role == "plate" else None
                if oriented_boxes is not None:
                    corner_values = _tensor_list(
                        getattr(oriented_boxes, "xyxyxyxy", None)
                    )
                    confidences = _tensor_list(getattr(oriented_boxes, "conf", None))
                    class_ids = _tensor_list(getattr(oriented_boxes, "cls", None))
                    for points, confidence, class_id_value in zip(
                        corner_values, confidences, class_ids, strict=False
                    ):
                        corners = tuple(
                            (float(point[0]), float(point[1])) for point in points
                        )
                        if len(corners) != 4:
                            raise RuntimeError(
                                "plate OBB inference returned a non-quadrilateral box"
                            )
                        class_id = int(class_id_value)
                        class_name = str(names[class_id])
                        xs = [point[0] for point in corners]
                        ys = [point[1] for point in corners]
                        bbox = BoundingBox(
                            min(xs),
                            min(ys),
                            max(xs),
                            max(ys),
                            score=float(confidence),
                        )
                        per_image.append(
                            RawDetection(
                                bbox=bbox,
                                confidence=float(confidence),
                                class_id=class_id,
                                class_name=class_name,
                                corners=corners,
                            )
                        )
                    output.append(per_image)
                    continue

                boxes = getattr(result, "boxes", None)
                if boxes is None:
                    output.append(per_image)
                    continue

                xyxy_values = _tensor_list(getattr(boxes, "xyxy", None))
                confidences = _tensor_list(getattr(boxes, "conf", None))
                class_ids = _tensor_list(getattr(boxes, "cls", None))
                for xyxy, confidence, class_id_value in zip(
                    xyxy_values, confidences, class_ids, strict=False
                ):
                    class_id = int(class_id_value)
                    class_name = (
                        str(names[class_id])
                        if isinstance(names, dict)
                        else str(names[class_id])
                    )
                    bbox = BoundingBox(
                        *(float(value) for value in xyxy), score=float(confidence)
                    )
                    if characters:
                        per_image.append(
                            CharacterDetection(
                                label=class_name,
                                confidence=float(confidence),
                                bbox=bbox,
                            )
                        )
                    else:
                        per_image.append(
                            RawDetection(
                                bbox=bbox,
                                confidence=float(confidence),
                                class_id=class_id,
                                class_name=class_name,
                            )
                        )
                output.append(per_image)
            start += chunk_size
        return output


def _is_cuda_out_of_memory(exc: BaseException) -> bool:
    """Recognize PyTorch CUDA OOM without importing torch during normal tests."""

    try:
        import torch

        if isinstance(exc, torch.cuda.OutOfMemoryError):
            return True
    except (ImportError, AttributeError):
        pass
    message = str(exc).lower()
    return "cuda" in message and "out of memory" in message


def _release_cuda_cache() -> None:
    """Release unused CUDA allocations before retrying a smaller crop batch."""

    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except (ImportError, AttributeError):
        return


def ensure_image_sequence(images: Iterable[np.ndarray]) -> list[np.ndarray]:
    """Materialize and validate images before passing them to Ultralytics."""

    materialized = list(images)
    for image in materialized:
        if not isinstance(image, np.ndarray) or image.ndim not in (2, 3):
            raise TypeError("Detector inputs must be numpy images")
        if image.size == 0:
            raise ValueError("Detector inputs may not be empty")
    return materialized


__all__ = [
    "EXPECTED_CHARACTER_CLASSES",
    "ACCEPTED_PLATE_CLASSES",
    "EXPECTED_OBJECT_CLASSES",
    "EXPECTED_OBB_PLATE_CLASSES",
    "EXPECTED_PLATE_CLASSES",
    "LoadedModelInfo",
    "MAX_CROP_BATCH_SIZE",
    "ModelContractError",
    "RawDetection",
    "YoloModelBundle",
    "file_sha256",
    "ordered_model_names",
    "validate_model_contract",
]
