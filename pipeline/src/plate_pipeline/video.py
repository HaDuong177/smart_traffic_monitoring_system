"""Video decoding, relative timestamps, annotation, and silent MP4 output."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import math
import os
from pathlib import Path
import queue
import threading
from typing import Any

import cv2
import numpy as np

from .schemas import BoundingBox, OCRObservation, PlateDetection, TrackDetection


class VideoOpenError(RuntimeError):
    """Raised when OpenCV cannot open a video reader or writer."""


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    frame_count: int
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class FramePacket:
    frame_index: int
    timestamp_seconds: float
    frame: np.ndarray


@dataclass(frozen=True, slots=True)
class _PrefetchFailure:
    error: BaseException


_PREFETCH_END = object()


def format_timestamp(seconds: float) -> str:
    """Format a relative video timestamp as ``HH:MM:SS.mmm``."""

    milliseconds = max(0, int(round(float(seconds) * 1000.0)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}.{milliseconds:03d}"


class VideoReader:
    """Iterate decoded frames while producing reliable relative timestamps."""

    def __init__(self, path: Path | str, *, prefetch_frames: int = 0) -> None:
        if (
            isinstance(prefetch_frames, bool)
            or not isinstance(prefetch_frames, int)
            or prefetch_frames < 0
        ):
            raise ValueError("prefetch_frames must be an integer >= 0")
        path_str = str(path).strip()
        is_remote_url = path_str.startswith(("http://", "https://", "rtsp://", "rtmp://"))
        if is_remote_url:
            self.path: Path | str = path_str
            self._capture = cv2.VideoCapture(path_str)
            if not self._capture.isOpened():
                self._capture.release()
                raise VideoOpenError(f"Cannot open input video URL: {path_str}")
        else:
            local_path = Path(path).expanduser().resolve()
            if not local_path.is_file():
                raise FileNotFoundError(f"Input video does not exist: {local_path}")
            self.path = local_path
            self._capture = cv2.VideoCapture(str(self.path))
            if not self._capture.isOpened():
                self._capture.release()
                raise VideoOpenError(f"Cannot open input video: {self.path}")

        width = int(round(self._capture.get(cv2.CAP_PROP_FRAME_WIDTH)))
        height = int(round(self._capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        fps = float(self._capture.get(cv2.CAP_PROP_FPS))
        frame_count = max(0, int(round(self._capture.get(cv2.CAP_PROP_FRAME_COUNT))))
        if width <= 0 or height <= 0 or not math.isfinite(fps) or fps <= 0:
            self._capture.release()
            raise VideoOpenError(
                f"Invalid video metadata for {self.path}: {width}x{height}, fps={fps}"
            )
        self.info = VideoInfo(
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            duration_seconds=(frame_count / fps if frame_count > 0 else 0.0),
        )
        self.prefetch_frames = prefetch_frames
        self._closed = False
        self._prefetch_stop = threading.Event()
        self._prefetch_thread: threading.Thread | None = None
        self._prefetch_queue: queue.Queue[Any] | None = None
        self._iteration_started = False

    def __iter__(self) -> Iterable[FramePacket]:
        if self._closed:
            raise RuntimeError("VideoReader is closed")
        if self.prefetch_frames <= 0:
            yield from self._decode_packets()
            return
        if self._iteration_started:
            raise RuntimeError("A prefetched VideoReader may only be iterated once")
        self._iteration_started = True
        self._prefetch_queue = queue.Queue(maxsize=self.prefetch_frames)
        self._prefetch_thread = threading.Thread(
            target=self._prefetch_loop,
            name="video-frame-prefetch",
            daemon=True,
        )
        self._prefetch_thread.start()
        try:
            while True:
                item = self._prefetch_queue.get()
                if item is _PREFETCH_END:
                    return
                if isinstance(item, _PrefetchFailure):
                    raise item.error
                yield item
        finally:
            self._prefetch_stop.set()
            self._join_prefetch(timeout=2.0)

    def _decode_packets(self) -> Iterable[FramePacket]:
        previous_timestamp = -1.0
        frame_index = 0
        while True:
            ok, frame = self._capture.read()
            if not ok:
                break

            fallback = frame_index / self.info.fps
            position_ms = float(self._capture.get(cv2.CAP_PROP_POS_MSEC))
            candidate = position_ms / 1000.0
            usable_position = (
                math.isfinite(candidate)
                and candidate >= 0
                and (frame_index == 0 or candidate > previous_timestamp)
            )
            timestamp = candidate if usable_position else fallback
            if frame_index == 0 and timestamp > (2.0 / self.info.fps):
                timestamp = 0.0
            if timestamp <= previous_timestamp:
                timestamp = max(fallback, previous_timestamp + 1.0 / self.info.fps)

            yield FramePacket(
                frame_index=frame_index,
                timestamp_seconds=float(timestamp),
                frame=frame,
            )
            previous_timestamp = float(timestamp)
            frame_index += 1

    def _prefetch_loop(self) -> None:
        try:
            for packet in self._decode_packets():
                if not self._put_prefetched(packet):
                    return
        except BaseException as exc:
            if not self._put_prefetched(_PrefetchFailure(exc)):
                return
        self._put_prefetched(_PREFETCH_END)

    def _put_prefetched(self, item: Any) -> bool:
        prefetch_queue = self._prefetch_queue
        if prefetch_queue is None:
            return False
        while not self._prefetch_stop.is_set():
            try:
                prefetch_queue.put(item, timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def _join_prefetch(self, *, timeout: float) -> None:
        thread = self._prefetch_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def close(self) -> None:
        if not self._closed:
            self._prefetch_stop.set()
            self._join_prefetch(timeout=1.0)
            self._capture.release()
            self._join_prefetch(timeout=1.0)
            self._closed = True

    def __enter__(self) -> "VideoReader":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


class AnnotatedVideoWriter:
    """Write a silent MP4 transactionally via ``annotated.partial.mp4``."""

    def __init__(self, run_directory: Path, info: VideoInfo) -> None:
        self.run_directory = Path(run_directory)
        self.final_path = self.run_directory / "annotated.mp4"
        self.partial_path = self.run_directory / "annotated.partial.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._writer = cv2.VideoWriter(
            str(self.partial_path),
            fourcc,
            info.fps,
            (info.width, info.height),
        )
        if not self._writer.isOpened():
            self._writer.release()
            self.partial_path.unlink(missing_ok=True)
            raise VideoOpenError(f"Cannot open output video: {self.partial_path}")
        self._size = (info.width, info.height)
        self._finished = False

    def write(self, frame: np.ndarray) -> None:
        height, width = frame.shape[:2]
        if (width, height) != self._size:
            raise ValueError(
                f"Output frame size changed from {self._size} to {(width, height)}"
            )
        self._writer.write(frame)

    def finish(self) -> Path:
        if self._finished:
            return self.final_path
        self._writer.release()
        os.replace(self.partial_path, self.final_path)
        self._finished = True
        return self.final_path

    def abort(self) -> None:
        if not self._finished:
            self._writer.release()
            self.partial_path.unlink(missing_ok=True)


def verify_output_video(
    path: Path | str,
    expected: VideoInfo,
    *,
    expected_frames: int,
) -> None:
    """Decode a completed MP4 and verify the published acceptance contract."""

    output_path = Path(path)
    capture = cv2.VideoCapture(str(output_path))
    if not capture.isOpened():
        capture.release()
        raise VideoOpenError(f"Cannot reopen completed output video: {output_path}")
    width = int(round(capture.get(cv2.CAP_PROP_FRAME_WIDTH)))
    height = int(round(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    decoded_frames = 0
    while True:
        ok, _ = capture.read()
        if not ok:
            break
        decoded_frames += 1
    capture.release()

    if (width, height) != (expected.width, expected.height):
        raise VideoOpenError(
            f"Output dimensions are {(width, height)}, expected "
            f"{(expected.width, expected.height)}"
        )
    if not math.isfinite(fps) or not math.isclose(
        fps, expected.fps, rel_tol=0.02, abs_tol=0.05
    ):
        raise VideoOpenError(f"Output FPS is {fps}, expected {expected.fps}")
    if decoded_frames != expected_frames:
        raise VideoOpenError(
            f"Output contains {decoded_frames} frames, expected {expected_frames}"
        )


_CLASS_COLORS: dict[str, tuple[int, int, int]] = {
    "person": (255, 160, 60),
    "bicycle": (220, 200, 40),
    "bus": (190, 80, 255),
    "car": (70, 220, 70),
    "motorcycle": (20, 180, 255),
    "truck": (255, 100, 100),
}


def _box_pixels(box: BoundingBox, width: int, height: int) -> tuple[int, int, int, int]:
    x1 = min(width - 1, max(0, int(round(box.x1))))
    y1 = min(height - 1, max(0, int(round(box.y1))))
    x2 = min(width - 1, max(0, int(round(box.x2))))
    y2 = min(height - 1, max(0, int(round(box.y2))))
    return x1, y1, x2, y2


def _draw_label(
    frame: np.ndarray,
    text: str,
    origin: tuple[int, int],
    color: tuple[int, int, int],
    *,
    scale: float,
) -> None:
    thickness = max(1, int(round(scale * 2)))
    (text_width, text_height), baseline = cv2.getTextSize(
        text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness
    )
    x, y = origin
    y = max(text_height + baseline + 2, y)
    cv2.rectangle(
        frame,
        (x, y - text_height - baseline - 4),
        (min(frame.shape[1] - 1, x + text_width + 4), y),
        color,
        -1,
    )
    cv2.putText(
        frame,
        text,
        (x + 2, y - baseline - 2),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (15, 15, 15),
        thickness,
        cv2.LINE_AA,
    )


def annotate_frame(
    frame: np.ndarray,
    tracks: Iterable[TrackDetection],
    observations: Iterable[OCRObservation | PlateDetection] = (),
    *,
    stable_class: Callable[[int], tuple[str | None, float]] | None = None,
    plate_decision: Callable[[int], Any | None] | None = None,
    draw_plates: bool = False,
) -> np.ndarray:
    """Draw object tracks and current plate readings on a copy of *frame*."""

    rendered = frame.copy()
    height, width = rendered.shape[:2]
    scale = max(0.45, min(0.8, width / 1600.0))
    line_width = max(1, int(round(width / 640.0)))

    for track in tracks:
        class_name = track.class_name
        if stable_class is not None:
            voted_name, _ = stable_class(track.track_id)
            class_name = voted_name or class_name
        color = _CLASS_COLORS.get(class_name, (200, 200, 200))
        x1, y1, x2, y2 = _box_pixels(track.bbox, width, height)
        cv2.rectangle(rendered, (x1, y1), (x2, y2), color, line_width)

        label_text = f"{class_name} #{track.track_id} {track.confidence:.2f}"
        if plate_decision is not None:
            decision = plate_decision(track.track_id)
            if decision is not None:
                status = getattr(decision, "status", "unknown")
                text = getattr(decision, "text", "")
                final_text = text if status == "accepted" and text else "UNKNOWN"
                label_text = f"{class_name} #{track.track_id} | {final_text}"

        _draw_label(
            rendered,
            label_text,
            (x1, y1),
            color,
            scale=scale,
        )

    if draw_plates:
        for observation in observations:
            decision = (
                plate_decision(observation.track_id)
                if plate_decision is not None
                else None
            )
            if decision is None:
                text = getattr(observation, "normalized_text", "DETECTED")
                status = "unknown"
            else:
                text = decision.text
                status = decision.status
            label = text if status == "accepted" else "UNKNOWN"
            color = (40, 220, 40) if status == "accepted" else (0, 210, 255)
            x1, y1, x2, y2 = _box_pixels(observation.plate_bbox, width, height)
            cv2.rectangle(rendered, (x1, y1), (x2, y2), color, line_width + 1)
            _draw_label(rendered, label, (x1, y1), color, scale=scale)

    return rendered


__all__ = [
    "AnnotatedVideoWriter",
    "FramePacket",
    "VideoInfo",
    "VideoOpenError",
    "VideoReader",
    "annotate_frame",
    "format_timestamp",
    "verify_output_video",
]
