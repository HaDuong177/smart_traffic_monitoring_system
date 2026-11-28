"""End-to-end orchestration for one offline input video."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any

import cv2

from .aggregation import (
    PlateDetectionAggregator,
    TemporalPlateAggregator,
    TrackPlateDecision,
)
from .config import AppConfig, load_config
from .models import YoloModelBundle
from .plate_reader import PlateReader
from .schemas import (
    ModelMetadata,
    PlateResult,
    RunMetadata,
    RunResult,
    RunSummary,
    VideoMetadata,
)
from .tracking import ObjectTracker, validate_tracker_config
from .video import (
    AnnotatedVideoWriter,
    VideoOpenError,
    VideoReader,
    annotate_frame,
    verify_output_video,
)


ProgressCallback = Callable[[int, int, float], None]


class VideoPlatePipeline:
    """Load configured models and process exactly one local video per call."""

    def __init__(
        self,
        config: AppConfig,
        *,
        model_bundle: YoloModelBundle | None = None,
        tracker_factory: Callable[..., ObjectTracker] = ObjectTracker,
        plate_reader_factory: Callable[..., PlateReader] = PlateReader,
        aggregator_factory: Callable[..., TemporalPlateAggregator] = (
            TemporalPlateAggregator.from_config
        ),
    ) -> None:
        self.config = config
        self._model_bundle = model_bundle
        self._tracker_factory = tracker_factory
        self._plate_reader_factory = plate_reader_factory
        self._aggregator_factory = aggregator_factory
        self.last_run_directory: Path | None = None
        self.last_profile: dict[str, Any] | None = None

    @classmethod
    def from_yaml(
        cls,
        config_path: Path | str,
        *,
        device: str | None = None,
        **kwargs: Any,
    ) -> "VideoPlatePipeline":
        config = load_config(config_path)
        if device is not None:
            config = config.with_device(device)
        return cls(config, **kwargs)

    def run(
        self,
        input_video: Path | str,
        output_root: Path | str,
        *,
        progress: ProgressCallback | None = None,
        detect_plates_only: bool = False,
        save_crops: bool = False,
        save_video: bool | None = None,
    ) -> RunResult:
        """Process one video and atomically publish MP4 plus versioned JSON."""

        should_save_video = (
            self.config.runtime.save_video
            if save_video is None
            else bool(save_video)
        )
        path_str = str(input_video).strip()
        is_remote_url = path_str.startswith(("http://", "https://", "rtsp://", "rtmp://"))
        self.last_run_directory = None
        self.last_profile = None

        if is_remote_url:
            source: Path | str = path_str
            raw_name = path_str.split("?")[0].split("/")[-1]
            stem = Path(raw_name).stem if raw_name else "stream_video"
        else:
            source_path = Path(input_video).expanduser().resolve()
            if not source_path.is_file():
                raise FileNotFoundError(f"Input video does not exist: {source_path}")
            source = source_path
            stem = source_path.stem

        # Always validate the tracker contract. Model files are required only when
        # the real bundle is loaded; injected fakes make deterministic tests cheap.
        self.config.validate_files(
            require_models=self._model_bundle is None,
            require_tracker=True,
            require_characters=not detect_plates_only,
        )
        validate_tracker_config(self.config.tracker.config)

        models = self._model_bundle or YoloModelBundle.load(
            self.config, load_characters=not detect_plates_only
        )
        tracker = self._tracker_factory(
            models.object_model,
            self.config.object,
            self.config.tracker.config,
            device=self.config.runtime.device,
            half=self.config.runtime.half,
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
            else self._aggregator_factory(self.config.aggregation)
        )
        reset_tracker = getattr(tracker, "reset", None)
        if callable(reset_tracker):
            reset_tracker()
        reset_aggregator = getattr(aggregator, "reset", None)
        if callable(reset_aggregator):
            reset_aggregator()

        output_root_path = Path(output_root).expanduser().resolve()
        if output_root_path.exists() and not output_root_path.is_dir():
            raise NotADirectoryError(f"Output root is not a directory: {output_root_path}")
        output_root_path.mkdir(parents=True, exist_ok=True)

        run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%fZ")
        run_directory = output_root_path / f"{stem}_{run_id}"
        run_directory.mkdir(parents=False, exist_ok=False)
        results_path = run_directory / "results.json"
        partial_results_path = run_directory / "results.partial.json"
        performance_path = run_directory / "performance.json"
        partial_performance_path = run_directory / "performance.partial.json"

        writer: AnnotatedVideoWriter | None = None
        final_video_path = run_directory / "annotated.mp4"
        crops_directory = run_directory / "crops"
        frames_processed = 0
        started = time.perf_counter()
        profile_enabled = bool(self.config.runtime.profile)
        stage_seconds: dict[str, float] = {}
        stage_calls: dict[str, int] = {}
        inference_frames = 0
        microbatch_flushes = 0

        def record_stage(name: str, elapsed: float) -> None:
            if not profile_enabled:
                return
            stage_seconds[name] = stage_seconds.get(name, 0.0) + float(elapsed)
            stage_calls[name] = stage_calls.get(name, 0) + 1

        reset_model_stats = getattr(models, "reset_inference_stats", None)
        if profile_enabled and callable(reset_model_stats):
            reset_model_stats()

        saved_vehicle_track_ids: set[int] = set()
        vehicle_crop_callback = None
        plate_crop_callback = None
        if save_crops:
            crops_directory.mkdir()

            def vehicle_crop_callback(track: Any, crop: Any) -> None:
                if track.track_id in saved_vehicle_track_ids:
                    return
                path = crops_directory / f"vehicle_track_{track.track_id:04d}.jpg"
                if not cv2.imwrite(str(path), crop):
                    raise RuntimeError(f"Cannot write vehicle crop: {path}")
                saved_vehicle_track_ids.add(track.track_id)

        try:
            # PASS 1: Video Inference & Full Temporal Aggregation
            frame_tracks: dict[int, list[Any]] = {}
            frame_observations: dict[int, list[Any]] = {}
            video_info = None

            with VideoReader(
                source,
                prefetch_frames=self.config.runtime.prefetch_frames,
            ) as reader:
                video_info = reader.info
                pending_inference: list[tuple[Any, list[Any]]] = []

                def flush_inference_batch() -> None:
                    nonlocal microbatch_flushes
                    if not pending_inference:
                        return
                    flush_started = time.perf_counter()
                    frames = [packet.frame for packet, _ in pending_inference]
                    track_batches = [tracks for _, tracks in pending_inference]
                    kwargs: dict[str, Any] = {}
                    if vehicle_crop_callback is not None:
                        kwargs["on_vehicle_crop"] = vehicle_crop_callback
                    if plate_crop_callback is not None:
                        kwargs["on_plate_crop"] = plate_crop_callback

                    single_method_name = (
                        "detect" if detect_plates_only else "read"
                    )
                    many_method_name = f"{single_method_name}_many"
                    many_method = getattr(plate_reader, many_method_name, None)
                    if callable(many_method):
                        observation_batches = many_method(
                            frames,
                            track_batches,
                            **kwargs,
                        )
                    else:
                        single_method = getattr(plate_reader, single_method_name)
                        observation_batches = [
                            single_method(frame, tracks, **kwargs)
                            for frame, tracks in zip(
                                frames, track_batches, strict=True
                            )
                        ]
                    if len(observation_batches) != len(pending_inference):
                        raise RuntimeError(
                            f"plate reader {many_method_name} returned a different "
                            "number of frame batches"
                        )
                    for (packet, _), observations in zip(
                        pending_inference,
                        observation_batches,
                        strict=True,
                    ):
                        materialized = list(observations)
                        aggregator.add_observations(materialized)
                        frame_observations[packet.frame_index] = materialized
                    microbatch_flushes += 1
                    record_stage(
                        "plate_ocr_microbatch",
                        time.perf_counter() - flush_started,
                    )
                    pending_inference.clear()

                packet_iterator = iter(reader)
                while True:
                    decode_wait_started = time.perf_counter()
                    try:
                        packet = next(packet_iterator)
                    except StopIteration:
                        break
                    record_stage(
                        "decode_wait",
                        time.perf_counter() - decode_wait_started,
                    )
                    should_infer = (
                        packet.frame_index % self.config.runtime.frame_stride == 0
                    )
                    if should_infer:
                        track_started = time.perf_counter()
                        tracks = tracker.update(
                            packet.frame,
                            frame_index=packet.frame_index,
                            timestamp_seconds=packet.timestamp_seconds,
                        )
                        record_stage(
                            "object_track",
                            time.perf_counter() - track_started,
                        )
                        inference_frames += 1
                        materialized_tracks = list(tracks)
                        aggregator.add_track_detections(materialized_tracks)
                        frame_tracks[packet.frame_index] = materialized_tracks
                        pending_inference.append((packet, materialized_tracks))
                        if (
                            len(pending_inference)
                            >= self.config.runtime.microbatch_frames
                        ):
                            flush_inference_batch()
                    else:
                        frame_tracks[packet.frame_index] = []
                        frame_observations[packet.frame_index] = []
                    frames_processed += 1
                    if progress is not None:
                        progress(
                            frames_processed,
                            reader.info.frame_count,
                            time.perf_counter() - started,
                        )

                # A video rarely ends exactly on a microbatch boundary.
                flush_inference_batch()

                if frames_processed == 0:
                    raise VideoOpenError(f"Input video contains no decodable frames: {source}")
                if (
                    reader.info.frame_count > 0
                    # MP4 demuxers commonly report a count that differs from
                    # decodable frames by one (especially stream-copy clips).
                    # Still reject material early truncation: at most 0.1%,
                    # with a one-frame minimum metadata tolerance.
                    and abs(frames_processed - reader.info.frame_count)
                    > max(1, int(reader.info.frame_count * 0.001))
                ):
                    raise VideoOpenError(
                        f"Input decode ended after {frames_processed} frames; "
                        f"container reports {reader.info.frame_count}"
                    )

            # Global aggregation consensus across all frames of the video
            finalize_started = time.perf_counter()
            plates = aggregator.finalize()
            record_stage("aggregation_finalize", time.perf_counter() - finalize_started)

            # PASS 2: Video Rendering with Global Plate Decisions applied to all frames
            if should_save_video:
                render_started = time.perf_counter()
                canonical_decisions: dict[int, Any] = {}
                for result in plates:
                    for appearance in getattr(result, "appearances", ()):
                        for tid in getattr(appearance, "track_ids", ()):
                            canonical_decisions[tid] = TrackPlateDecision(
                                track_id=tid,
                                text=getattr(result, "text", "") or "",
                                status=getattr(result, "status", "unknown"),
                                confidence=getattr(result, "confidence", 0.0),
                                vehicle_class=getattr(result, "vehicle_class", ""),
                                observation_count=getattr(result, "observation_count", 1),
                                valid_format=getattr(result, "status", "") == "accepted",
                                span=getattr(appearance, "span", None),
                            )

                def global_plate_decision(track_id: int) -> Any:
                    if track_id in canonical_decisions:
                        return canonical_decisions[track_id]
                    getter = getattr(aggregator, "decision_for_track", None)
                    return getter(track_id) if callable(getter) else None

                rendering_observations = frame_observations
                rendering_tracks = frame_tracks

                with VideoReader(
                    source,
                    prefetch_frames=self.config.runtime.prefetch_frames,
                ) as reader:
                    writer = AnnotatedVideoWriter(run_directory, reader.info)
                    for packet in reader:
                        tracks = rendering_tracks.get(packet.frame_index, [])
                        observations = rendering_observations.get(packet.frame_index, [])
                        annotated = annotate_frame(
                            packet.frame,
                            tracks,
                            observations,
                            stable_class=getattr(tracker, "stable_class", None),
                            plate_decision=global_plate_decision,
                        )
                        writer.write(annotated)

                    writer.finish()
                    verify_output_video(
                        writer.final_path,
                        reader.info,
                        expected_frames=frames_processed,
                    )
                record_stage("render_video", time.perf_counter() - render_started)

            elapsed_seconds = time.perf_counter() - started

            # Attach per-track detections to each PlateResult for complete API schema
            populated_plates = []
            for plate in plates:
                plate_track_ids = set()
                for appearance in getattr(plate, "appearances", ()):
                    plate_track_ids.update(getattr(appearance, "track_ids", ()))
                if not plate_track_ids:
                    plate_track_ids.add(plate.id)

                track_dets = []
                for frame_idx in sorted(frame_tracks.keys()):
                    for trk in frame_tracks[frame_idx]:
                        if trk.track_id in plate_track_ids:
                            track_dets.append(trk)

                populated_plates.append(
                    PlateResult(
                        id=plate.id,
                        text=plate.text,
                        status=plate.status,
                        confidence=plate.confidence,
                        vehicle_class=plate.vehicle_class,
                        observation_count=plate.observation_count,
                        appearances=plate.appearances,
                        detections=tuple(track_dets),
                    )
                )

            result = RunResult(
                run=RunMetadata(
                    source_video=source,
                    annotated_video=Path("annotated.mp4") if should_save_video else None,
                    device=self.config.runtime.device,
                    frames_processed=frames_processed,
                    elapsed_seconds=float(elapsed_seconds),
                    video=VideoMetadata(
                        width=video_info.width if video_info else 0,
                        height=video_info.height if video_info else 0,
                        fps=video_info.fps if video_info else 0.0,
                        duration_seconds=video_info.duration_seconds if video_info else 0.0,
                    ),
                ),
                models=self._model_metadata(models),
                summary=RunSummary(
                    unique_plates=sum(
                        plate.status == "accepted" for plate in populated_plates
                    ),
                    accepted=sum(plate.status == "accepted" for plate in populated_plates),
                    uncertain=sum(plate.status == "unknown" for plate in populated_plates),
                ),
                plates=populated_plates,
            )

            serialize_started = time.perf_counter()
            with partial_results_path.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(
                    result.to_output_payload(),
                    stream,
                    ensure_ascii=False,
                    indent=2,
                )
                stream.write("\n")
            os.replace(partial_results_path, results_path)
            record_stage("serialize_results", time.perf_counter() - serialize_started)

            if profile_enabled:
                total_wall = time.perf_counter() - started
                model_stats_getter = getattr(models, "inference_stats", None)
                model_stats = (
                    model_stats_getter()
                    if callable(model_stats_getter)
                    else {}
                )
                # Object inference is invoked by ObjectTracker rather than the
                # crop-model helper, so include its measured wall time here as
                # an end-to-end detector+association model lane.  Without this
                # entry a vehicle-free video misleadingly reports zero model
                # time even though object YOLO dominates every frame.
                if "object" not in model_stats and "object_track" in stage_seconds:
                    model_stats["object"] = {
                        "calls": stage_calls["object_track"],
                        "images": inference_frames,
                        "wall_seconds": round(stage_seconds["object_track"], 6),
                        "batch_sizes": [1],
                        "includes_tracking": True,
                    }
                model_wall = sum(
                    float(values.get("wall_seconds", 0.0))
                    for values in model_stats.values()
                )
                profile_payload: dict[str, Any] = {
                    "schema_version": "1.0",
                    "source_video": str(source),
                    "device": self.config.runtime.device,
                    "precision": self.config.runtime.precision,
                    "frames_processed": frames_processed,
                    "inference_frames": inference_frames,
                    "microbatch_flushes": microbatch_flushes,
                    "microbatch_frames": self.config.runtime.microbatch_frames,
                    "prefetch_frames": self.config.runtime.prefetch_frames,
                    "elapsed_seconds": round(total_wall, 6),
                    "effective_fps": round(
                        frames_processed / total_wall if total_wall > 0 else 0.0,
                        4,
                    ),
                    "stages": {
                        name: {
                            "calls": stage_calls[name],
                            "wall_seconds": round(seconds, 6),
                        }
                        for name, seconds in sorted(stage_seconds.items())
                    },
                    "models": model_stats,
                    "model_wall_ratio": round(
                        model_wall / total_wall if total_wall > 0 else 0.0,
                        6,
                    ),
                }
                with partial_performance_path.open(
                    "w", encoding="utf-8", newline="\n"
                ) as stream:
                    json.dump(
                        profile_payload,
                        stream,
                        ensure_ascii=False,
                        indent=2,
                    )
                    stream.write("\n")
                os.replace(partial_performance_path, performance_path)
                self.last_profile = profile_payload
            self.last_run_directory = run_directory
            return result
        except BaseException:
            # KeyboardInterrupt is intentionally included so Ctrl+C cannot leave
            # a partial MP4 or a run directory that looks complete.
            if writer is not None:
                writer.abort()
            partial_results_path.unlink(missing_ok=True)
            partial_performance_path.unlink(missing_ok=True)
            results_path.unlink(missing_ok=True)
            performance_path.unlink(missing_ok=True)
            final_video_path.unlink(missing_ok=True)
            shutil.rmtree(crops_directory, ignore_errors=True)
            try:
                run_directory.rmdir()
            except OSError:
                # Never recursively delete: an unexpected file may belong to the
                # caller or be useful for diagnosing an interrupted encoder.
                pass
            raise
        finally:
            if callable(reset_tracker):
                reset_tracker()

    @staticmethod
    def _model_metadata(models: Any) -> dict[str, ModelMetadata]:
        metadata: dict[str, ModelMetadata] = {}
        for role in ("object", "plate", "characters"):
            if role not in models.infos:
                continue
            info = models.infos[role]
            metadata[role] = ModelMetadata(
                path=info.path,
                sha256=info.digest,
                classes=list(info.classes),
            )
        return metadata


__all__ = ["ProgressCallback", "VideoPlatePipeline"]
