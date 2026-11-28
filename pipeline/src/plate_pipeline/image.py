"""Single-image execution of the object, plate, and character YOLO models."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any

import cv2

from .aggregation import PlateDetectionAggregator, TemporalPlateAggregator
from .config import AppConfig, load_config
from .models import YoloModelBundle
from .plate_reader import PlateReader
from .schemas import OCRObservation, PlateDetection, TrackDetection
from .video import annotate_frame


class ImagePlatePipeline:
    """Run the complete recognition chain over one still image.

    The object detector runs on the full image.  The plate detector then runs
    only on detected vehicle crops and the character detector only on detected
    plate crops, matching the video pipeline's production path.
    """

    def __init__(
        self,
        config: AppConfig,
        *,
        model_bundle: YoloModelBundle | Any | None = None,
        plate_reader_factory: Any = PlateReader,
    ) -> None:
        self.config = config
        self._model_bundle = model_bundle
        self._plate_reader_factory = plate_reader_factory
        self.last_run_directory: Path | None = None

    @classmethod
    def from_yaml(
        cls,
        config_path: Path | str,
        *,
        device: str | None = None,
        **kwargs: Any,
    ) -> "ImagePlatePipeline":
        config = load_config(config_path)
        if device is not None:
            config = config.with_device(device)
        return cls(config, **kwargs)

    def run(
        self,
        input_image: Path | str,
        output_root: Path | str,
        *,
        detect_plates_only: bool = False,
        save_crops: bool = False,
    ) -> dict[str, Any]:
        """Process one image and publish ``annotated.jpg`` plus ``results.json``.

        When *save_crops* is true, persist the exact vehicle and plate crops
        passed to the plate and character models under ``crops/``.
        """

        source = Path(input_image).expanduser().resolve()
        self.last_run_directory = None
        if not source.is_file():
            raise FileNotFoundError(f"Input image does not exist: {source}")
        image = cv2.imread(str(source), cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            raise ValueError(f"Cannot decode input image: {source}")

        self.config.validate_files(
            require_models=self._model_bundle is None,
            require_tracker=False,
            require_characters=not detect_plates_only,
        )
        models = self._model_bundle or YoloModelBundle.load(
            self.config, load_characters=not detect_plates_only
        )
        plate_reader = self._plate_reader_factory(
            models,
            self.config.plate,
            self.config.characters,
            self.config.runtime.device,
        )
        aggregator = (
            PlateDetectionAggregator()
            if detect_plates_only
            else TemporalPlateAggregator.from_config(self.config.aggregation)
        )

        output_root_path = Path(output_root).expanduser().resolve()
        if output_root_path.exists() and not output_root_path.is_dir():
            raise NotADirectoryError(f"Output root is not a directory: {output_root_path}")
        output_root_path.mkdir(parents=True, exist_ok=True)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
        run_directory = output_root_path / f"{source.stem}_{run_id}"
        run_directory.mkdir(parents=False, exist_ok=False)
        image_path = run_directory / "annotated.jpg"
        partial_image_path = run_directory / "annotated.partial.jpg"
        results_path = run_directory / "results.json"
        partial_results_path = run_directory / "results.partial.json"
        crops_directory = run_directory / "crops"
        started = time.perf_counter()

        try:
            object_batches = models.predict_objects(
                [image], self.config.object, device=self.config.runtime.device
            )
            if len(object_batches) != 1:
                raise RuntimeError("object model returned a different number of batches")
            tracks = [
                TrackDetection(
                    track_id=index,
                    class_id=detection.class_id,
                    class_name=detection.class_name,
                    confidence=detection.confidence,
                    bbox=detection.bbox,
                )
                for index, detection in enumerate(object_batches[0], start=1)
            ]
            aggregator.add_track_detections(tracks)
            vehicle_crop_callback = None
            plate_crop_callback = None
            if save_crops:
                crops_directory.mkdir()
                vehicle_crop_callback = self._crop_writer(crops_directory, "vehicle")
            observations: list[OCRObservation | PlateDetection] = (
                plate_reader.detect(
                    image,
                    tracks,
                    on_vehicle_crop=vehicle_crop_callback,
                    on_plate_crop=plate_crop_callback,
                )
                if detect_plates_only
                else plate_reader.read(
                    image,
                    tracks,
                    on_vehicle_crop=vehicle_crop_callback,
                    on_plate_crop=plate_crop_callback,
                )
            )
            aggregator.add_observations(observations)
            plates = aggregator.finalize()

            annotated = annotate_frame(
                image,
                tracks,
                observations,
                plate_decision=aggregator.decision_for_track,
            )
            if not cv2.imwrite(str(partial_image_path), annotated):
                raise RuntimeError(f"Cannot write annotated image: {partial_image_path}")
            os.replace(partial_image_path, image_path)

            payload = {
                "source_image": str(source),
                "annotated_image": "annotated.jpg",
                "device": self.config.runtime.device,
                "elapsed_seconds": round(time.perf_counter() - started, 6),
                "models": self._model_metadata(models),
                "objects": [self._track_payload(track) for track in tracks],
                "plates": [plate.to_dict() for plate in plates],
            }
            with partial_results_path.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(partial_results_path, results_path)
            self.last_run_directory = run_directory
            return payload
        except BaseException:
            partial_image_path.unlink(missing_ok=True)
            image_path.unlink(missing_ok=True)
            partial_results_path.unlink(missing_ok=True)
            results_path.unlink(missing_ok=True)
            shutil.rmtree(crops_directory, ignore_errors=True)
            try:
                run_directory.rmdir()
            except OSError:
                pass
            raise

    @staticmethod
    def _track_payload(track: TrackDetection) -> dict[str, Any]:
        return {
            "id": track.track_id,
            "class": track.class_name,
            "confidence": round(float(track.confidence), 6),
            "bbox_xyxy": [round(value, 3) for value in track.bbox.to_list()],
        }

    @staticmethod
    def _crop_writer(crops_directory: Path, kind: str) -> Any:
        def write_crop(item: TrackDetection | PlateDetection, crop: Any) -> None:
            path = crops_directory / f"{kind}_track_{item.track_id:03d}.jpg"
            if not cv2.imwrite(str(path), crop):
                raise RuntimeError(f"Cannot write {kind} crop: {path}")

        return write_crop

    @staticmethod
    def _model_metadata(models: Any) -> dict[str, Any]:
        return {
            role: {
                "path": str(info.path),
                "sha256": info.digest,
                "classes": list(info.classes),
            }
            for role, info in models.infos.items()
        }


__all__ = ["ImagePlatePipeline"]
