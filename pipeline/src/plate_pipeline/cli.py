"""Command-line entrypoint for offline single-video processing."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

from .image import ImagePlatePipeline
from .pipeline import VideoPlatePipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plate-detector-gpu",
        description="Detect vehicles and read Vietnamese licence plates from one video or image.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=str, help="Input video path or HTTP/RTSP URL")
    source.add_argument("--image", type=Path, help="Input image path")
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Root directory in which a unique run directory will be created",
    )
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="YAML configuration path",
    )
    parser.add_argument(
        "--device",
        default=None,
        help="Optional Ultralytics device override, for example cpu or 0",
    )
    parser.add_argument(
        "--detect-plates-only",
        action="store_true",
        help="Detect plate boxes inside vehicle crops without loading/running OCR",
    )
    parser.add_argument(
        "--save-crops",
        action="store_true",
        help="Save vehicle (and plate) crops used by the models into a crops/ subdirectory",
    )
    parser.add_argument(
        "--save-video",
        action="store_true",
        default=None,
        help="Save annotated video with bounding boxes and plate labels (Pass 2)",
    )
    return parser


class _ConsoleProgress:
    def __init__(self) -> None:
        self._last_reported = 0
        self._last_time = time.monotonic()

    def __call__(self, processed: int, total: int, elapsed: float) -> None:
        now = time.monotonic()
        finished = total > 0 and processed >= total
        if processed != 1 and processed - self._last_reported < 25 and not finished:
            if now - self._last_time < 10.0:
                return
        self._last_reported = processed
        self._last_time = now
        total_text = str(total) if total > 0 else "?"
        rate = processed / elapsed if elapsed > 0 else 0.0
        print(
            f"Frames {processed}/{total_text} | {elapsed:.1f}s | {rate:.2f} FPS",
            flush=True,
        )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.image is not None:
            pipeline = ImagePlatePipeline.from_yaml(args.config, device=args.device)
            result = pipeline.run(
                args.image,
                args.output,
                detect_plates_only=args.detect_plates_only,
                save_crops=args.save_crops,
            )
        else:
            pipeline = VideoPlatePipeline.from_yaml(args.config, device=args.device)
            result = pipeline.run(
                args.input,
                args.output,
                progress=_ConsoleProgress(),
                detect_plates_only=args.detect_plates_only,
                save_crops=args.save_crops,
                save_video=args.save_video,
            )
    except (FileNotFoundError, NotADirectoryError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted by user; partial output was removed.", file=sys.stderr)
        return 130
    except Exception as exc:  # Ultralytics/codec errors are surfaced without a traceback.
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 1

    run_directory = pipeline.last_run_directory
    if run_directory is None:  # Defensive: a successful run always sets this.
        print("Error: pipeline did not publish its run directory", file=sys.stderr)
        return 2
    result_path = run_directory / "results.json"
    if args.image is not None:
        print(f"Completed: {len(result['objects'])} objects detected")
        print(f"Plate records: {len(result['plates'])}")
        print(f"JSON: {result_path}")
        print(f"Image: {result_path.parent / 'annotated.jpg'}")
        return 0

    print(f"Completed: {result.run.frames_processed} frames")
    if args.detect_plates_only:
        print(f"Vehicle tracks with a detected plate: {len(result.plates)}")
    else:
        print(f"Identified plates: {result.summary.unique_plates}")
        print(f"Unknown vehicles: {result.summary.uncertain}")
    print(f"JSON: {result_path}")
    if result.run.annotated_video is not None:
        print(f"Video: {result_path.parent / result.run.annotated_video}")
    if args.save_crops:
        print(f"Crops: {result_path.parent / 'crops'}")
    return 0


__all__ = ["build_parser", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
