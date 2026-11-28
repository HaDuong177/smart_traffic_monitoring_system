"""Giao diện command line mỏng cho VideoPlatePipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from .pipeline import VideoPlatePipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plate-detector-minimal",
        description="Track vehicles and read Vietnamese plates from one video.",
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--device", help="For example: cpu or 0")
    parser.add_argument("--save-video", action="store_true")
    args = parser.parse_args(argv)

    try:
        pipeline = VideoPlatePipeline.from_yaml(args.config, device=args.device)
        results = pipeline.run(args.input, args.output, save_video=args.save_video)
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        parser.error(str(error))

    print(f"Completed: {len(results)} tracks")
    print(f"Results: {pipeline.last_run_directory / 'results.json'}")
    return 0


__all__ = ["main"]
