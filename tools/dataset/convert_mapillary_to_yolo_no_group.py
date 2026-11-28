#!/usr/bin/env python3
"""Convert selected Mapillary Vistas v2.0 polygons to YOLO detection labels.

The converter intentionally requires ``--execute`` before it writes anything.
Without that flag it validates the source dataset and prints the planned work.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence


# YOLO IDs are deliberately compact and stable. All five Mapillary human labels,
# including Person Group, are merged into class 0 as requested.
TARGET_CLASSES: tuple[dict[str, Any], ...] = (
    {
        "id": 0,
        "name": "person",
        "source_labels": (
            "human--person--individual",
            "human--rider--bicyclist",
            "human--rider--motorcyclist",
            "human--rider--other-rider",
        ),
    },
    {
        "id": 1,
        "name": "bicycle",
        "source_labels": ("object--vehicle--bicycle",),
    },
    {
        "id": 2,
        "name": "bus",
        "source_labels": ("object--vehicle--bus",),
    },
    {
        "id": 3,
        "name": "car",
        "source_labels": ("object--vehicle--car",),
    },
    {
        "id": 4,
        "name": "motorcycle",
        "source_labels": ("object--vehicle--motorcycle",),
    },
    {
        "id": 5,
        "name": "truck",
        "source_labels": ("object--vehicle--truck",),
    },
)

SOURCE_TO_TARGET: dict[str, tuple[int, str]] = {
    source_label: (int(target["id"]), str(target["name"]))
    for target in TARGET_CLASSES
    for source_label in target["source_labels"]
}

SPLITS: dict[str, dict[str, str | None]] = {
    "train": {"source": "training", "annotations": "training/v2.0/polygons"},
    "val": {"source": "validation", "annotations": "validation/v2.0/polygons"},
    # The official Mapillary test split contains images only; it has no public GT.
    "test": {"source": "testing", "annotations": None},
}


@dataclass(frozen=True)
class SplitItem:
    split: str
    image_path: Path
    annotation_path: Path | None


@dataclass
class ItemResult:
    split: str
    image_name: str
    boxes: int = 0
    source_objects: int = 0
    skipped_degenerate: int = 0
    reused_image: bool = False
    class_counts: dict[str, int] | None = None


@dataclass
class SplitStats:
    images: int = 0
    label_files: int = 0
    boxes: int = 0
    source_objects: int = 0
    negative_images: int = 0
    skipped_degenerate: int = 0
    reused_images: int = 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Convert Mapillary Vistas v2.0 polygons to a six-class YOLO "
            "detection dataset. No files are written unless --execute is set."
        )
    )
    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=Path("dataset"),
        help="Mapillary dataset root (default: ./dataset)",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("mapillary_yolo_human_vehicles"),
        help="Output root (default: ./mapillary_yolo_human_vehicles)",
    )
    parser.add_argument(
        "--splits",
        nargs="+",
        choices=tuple(SPLITS),
        default=list(SPLITS),
        help="Splits to convert (default: train val test)",
    )
    parser.add_argument(
        "--max-images-per-split",
        type=int,
        default=0,
        metavar="N",
        help="Limit each split for a smoke test; 0 means all images (default: 0)",
    )
    parser.add_argument(
        "--image-mode",
        choices=("hardlink", "copy", "symlink"),
        default="hardlink",
        help="How source images are placed in output (default: hardlink)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=min(8, max(1, os.cpu_count() or 1)),
        help="Concurrent file workers (default: min(8, CPU count))",
    )
    parser.add_argument(
        "--min-box-pixels",
        type=float,
        default=1.0,
        help="Skip boxes narrower/shorter than this many pixels (default: 1.0)",
    )
    parser.add_argument(
        "--allow-existing",
        action="store_true",
        help="Reuse matching images and overwrite generated metadata/labels in a non-empty output",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually write the output; without this flag the command is a dry run",
    )
    args = parser.parse_args(argv)

    if args.max_images_per_split < 0:
        parser.error("--max-images-per-split must be >= 0")
    if args.workers < 1:
        parser.error("--workers must be >= 1")
    if not math.isfinite(args.min_box_pixels) or args.min_box_pixels < 0:
        parser.error("--min-box-pixels must be finite and >= 0")
    # argparse allows duplicates with nargs; preserve order while removing them.
    args.splits = list(dict.fromkeys(args.splits))
    return args


def resolved(path: Path) -> Path:
    return path.expanduser().resolve()


def validate_source_config(dataset_root: Path) -> None:
    config_path = dataset_root / "config_v2.0.json"
    if not config_path.is_file():
        raise FileNotFoundError(f"Missing Mapillary config: {config_path}")

    with config_path.open("r", encoding="utf-8-sig") as handle:
        config = json.load(handle)

    labels = config.get("labels")
    if not isinstance(labels, list):
        raise ValueError(f"Invalid labels array in {config_path}")
    available = {entry.get("name") for entry in labels if isinstance(entry, dict)}
    missing = sorted(set(SOURCE_TO_TARGET).difference(available))
    if missing:
        raise ValueError(f"Source labels missing from config_v2.0.json: {missing}")


def discover_items(
    dataset_root: Path,
    splits: Sequence[str],
    max_images_per_split: int,
) -> dict[str, list[SplitItem]]:
    selected: dict[str, list[SplitItem]] = {}
    for split in splits:
        spec = SPLITS[split]
        source_name = str(spec["source"])
        image_dir = dataset_root / source_name / "images"
        if not image_dir.is_dir():
            raise FileNotFoundError(f"Missing image directory: {image_dir}")

        images = sorted(image_dir.glob("*.jpg"), key=lambda path: path.name)
        if max_images_per_split:
            images = images[:max_images_per_split]

        annotation_spec = spec["annotations"]
        annotation_dir = dataset_root / str(annotation_spec) if annotation_spec else None
        if annotation_dir is not None and not annotation_dir.is_dir():
            raise FileNotFoundError(f"Missing polygon directory: {annotation_dir}")

        items = [
            SplitItem(
                split=split,
                image_path=image,
                annotation_path=(annotation_dir / f"{image.stem}.json") if annotation_dir else None,
            )
            for image in images
        ]
        missing_annotations = [
            item.annotation_path
            for item in items
            if item.annotation_path is not None and not item.annotation_path.is_file()
        ]
        if missing_annotations:
            preview = ", ".join(str(path) for path in missing_annotations[:5])
            raise FileNotFoundError(
                f"{len(missing_annotations)} selected images have no polygon JSON; first: {preview}"
            )
        selected[split] = items
    return selected


def iter_polygon_points(node: Any) -> Iterator[tuple[float, float]]:
    """Yield coordinate pairs from a polygon, tolerating extra nesting."""
    if not isinstance(node, (list, tuple)):
        return
    if (
        len(node) >= 2
        and isinstance(node[0], (int, float))
        and not isinstance(node[0], bool)
        and isinstance(node[1], (int, float))
        and not isinstance(node[1], bool)
    ):
        x, y = float(node[0]), float(node[1])
        if math.isfinite(x) and math.isfinite(y):
            yield x, y
        return
    for child in node:
        yield from iter_polygon_points(child)


def polygon_to_yolo_box(
    polygon: Any,
    image_width: float,
    image_height: float,
    min_box_pixels: float,
) -> tuple[float, float, float, float] | None:
    points = list(iter_polygon_points(polygon))
    if len(set(points)) < 3:
        return None

    xs, ys = zip(*points)
    max_pixel_x = image_width - 1.0
    max_pixel_y = image_height - 1.0
    x_min = max(0.0, min(max_pixel_x, min(xs)))
    x_max = max(0.0, min(max_pixel_x, max(xs)))
    y_min = max(0.0, min(max_pixel_y, min(ys)))
    y_max = max(0.0, min(max_pixel_y, max(ys)))

    box_width = x_max - x_min
    box_height = y_max - y_min
    if box_width < min_box_pixels or box_height < min_box_pixels:
        return None

    center_x = ((x_min + x_max) / 2.0) / image_width
    center_y = ((y_min + y_max) / 2.0) / image_height
    norm_width = box_width / image_width
    norm_height = box_height / image_height
    values = (center_x, center_y, norm_width, norm_height)
    if not all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in values):
        return None
    return values


def convert_annotation(
    annotation_path: Path,
    min_box_pixels: float,
) -> tuple[list[str], Counter[str], int, int]:
    with annotation_path.open("r", encoding="utf-8-sig") as handle:
        annotation = json.load(handle)

    try:
        image_width = float(annotation["width"])
        image_height = float(annotation["height"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid dimensions in {annotation_path}") from error
    if (
        not math.isfinite(image_width)
        or not math.isfinite(image_height)
        or image_width <= 0
        or image_height <= 0
    ):
        raise ValueError(f"Non-positive/non-finite dimensions in {annotation_path}")

    objects = annotation.get("objects")
    if not isinstance(objects, list):
        raise ValueError(f"Invalid objects array in {annotation_path}")

    lines: list[str] = []
    class_counts: Counter[str] = Counter()
    skipped_degenerate = 0
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        target = SOURCE_TO_TARGET.get(obj.get("label"))
        if target is None:
            continue
        box = polygon_to_yolo_box(
            obj.get("polygon"), image_width, image_height, min_box_pixels
        )
        if box is None:
            skipped_degenerate += 1
            continue
        class_id, class_name = target
        lines.append(
            f"{class_id} " + " ".join(f"{value:.8f}" for value in box)
        )
        class_counts[class_name] += 1
    return lines, class_counts, len(objects), skipped_degenerate


def place_image(source: Path, destination: Path, mode: str, allow_existing: bool) -> bool:
    """Place one image and return True when an existing image was reused."""
    if destination.exists() or destination.is_symlink():
        if not allow_existing:
            raise FileExistsError(f"Output image already exists: {destination}")
        if source.stat().st_size != destination.stat().st_size:
            raise FileExistsError(
                f"Existing output image has a different size: {destination}"
            )
        return True

    if mode == "hardlink":
        try:
            os.link(source, destination)
        except OSError as error:
            raise OSError(
                f"Cannot hardlink {source} -> {destination}. "
                "Use --image-mode copy if source/output are on different volumes."
            ) from error
    elif mode == "copy":
        shutil.copy2(source, destination)
    elif mode == "symlink":
        destination.symlink_to(source)
    else:  # pragma: no cover - argparse prevents this
        raise ValueError(f"Unsupported image mode: {mode}")
    return False


def write_text_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def process_item(
    item: SplitItem,
    output_root: Path,
    image_mode: str,
    allow_existing: bool,
    min_box_pixels: float,
) -> ItemResult:
    destination_image = output_root / "images" / item.split / item.image_path.name
    reused = place_image(item.image_path, destination_image, image_mode, allow_existing)

    if item.annotation_path is None:
        return ItemResult(
            split=item.split,
            image_name=item.image_path.name,
            reused_image=reused,
            class_counts={},
        )

    lines, class_counts, source_objects, skipped = convert_annotation(
        item.annotation_path, min_box_pixels
    )
    label_path = output_root / "labels" / item.split / f"{item.image_path.stem}.txt"
    content = "\n".join(lines)
    if content:
        content += "\n"
    write_text_atomic(label_path, content)
    return ItemResult(
        split=item.split,
        image_name=item.image_path.name,
        boxes=len(lines),
        source_objects=source_objects,
        skipped_degenerate=skipped,
        reused_image=reused,
        class_counts=dict(class_counts),
    )


def ensure_safe_output(dataset_root: Path, output_root: Path, allow_existing: bool) -> None:
    if output_root == dataset_root or dataset_root in output_root.parents:
        raise ValueError("Output root must be outside the source dataset directory")
    if output_root.exists() and any(output_root.iterdir()) and not allow_existing:
        raise FileExistsError(
            f"Output is not empty: {output_root}. Choose a new directory or use --allow-existing."
        )


def create_output_directories(output_root: Path, splits: Iterable[str]) -> None:
    output_root.mkdir(parents=True, exist_ok=True)
    for split in splits:
        (output_root / "images" / split).mkdir(parents=True, exist_ok=True)
        (output_root / "labels" / split).mkdir(parents=True, exist_ok=True)


def build_data_yaml(output_root: Path) -> str:
    lines = [
        "# Generated by tools/convert_mapillary_to_yolo.py",
        f"path: {json.dumps(output_root.as_posix(), ensure_ascii=False)}",
        "train: images/train",
        "val: images/val",
        "test: images/test  # Official Mapillary test images; no public labels",
        "names:",
    ]
    lines.extend(f"  {target['id']}: {target['name']}" for target in TARGET_CLASSES)
    return "\n".join(lines) + "\n"


def print_plan(
    dataset_root: Path,
    output_root: Path,
    selected: dict[str, list[SplitItem]],
    args: argparse.Namespace,
) -> None:
    mode = "EXECUTE" if args.execute else "DRY RUN (no files will be written)"
    print(f"Mode: {mode}")
    print(f"Dataset root: {dataset_root}")
    print(f"Output root:  {output_root}")
    print(f"Image mode:   {args.image_mode}")
    print("Classes:")
    for target in TARGET_CLASSES:
        print(f"  {target['id']}: {target['name']}")
        for source in target["source_labels"]:
            print(f"     <- {source}")
    print("Selected images:")
    for split, items in selected.items():
        suffix = " (images only; no public labels)" if split == "test" else ""
        print(f"  {split}: {len(items):,}{suffix}")


def run_conversion(
    selected: dict[str, list[SplitItem]],
    output_root: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, SplitStats], Counter[str]]:
    stats = {split: SplitStats() for split in selected}
    total_class_counts: Counter[str] = Counter()
    all_items = [item for items in selected.values() for item in items]
    completed = 0

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures: dict[Future[ItemResult], SplitItem] = {
            executor.submit(
                process_item,
                item,
                output_root,
                args.image_mode,
                args.allow_existing,
                args.min_box_pixels,
            ): item
            for item in all_items
        }
        try:
            for future in as_completed(futures):
                result = future.result()
                split_stats = stats[result.split]
                split_stats.images += 1
                split_stats.boxes += result.boxes
                split_stats.source_objects += result.source_objects
                split_stats.skipped_degenerate += result.skipped_degenerate
                split_stats.reused_images += int(result.reused_image)
                if result.split != "test":
                    split_stats.label_files += 1
                    split_stats.negative_images += int(result.boxes == 0)
                total_class_counts.update(result.class_counts or {})
                completed += 1
                if completed % 250 == 0 or completed == len(all_items):
                    print(f"Processed {completed:,}/{len(all_items):,} images", flush=True)
        except BaseException:
            for pending in futures:
                pending.cancel()
            raise
    return stats, total_class_counts


def write_metadata(
    dataset_root: Path,
    output_root: Path,
    args: argparse.Namespace,
    stats: dict[str, SplitStats],
    class_counts: Counter[str],
) -> None:
    write_text_atomic(output_root / "data.yaml", build_data_yaml(output_root))
    class_names = "\n".join(str(target["name"]) for target in TARGET_CLASSES) + "\n"
    write_text_atomic(output_root / "classes.txt", class_names)

    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_dataset": str(dataset_root),
        "format": "YOLO detection (normalized xywh)",
        "image_mode": args.image_mode,
        "max_images_per_split": args.max_images_per_split,
        "min_box_pixels": args.min_box_pixels,
        "classes": [
            {
                "id": target["id"],
                "name": target["name"],
                "source_labels": list(target["source_labels"]),
            }
            for target in TARGET_CLASSES
        ],
        "class_box_counts": {
            str(target["name"]): class_counts[str(target["name"])]
            for target in TARGET_CLASSES
        },
        "splits": {split: asdict(split_stats) for split, split_stats in stats.items()},
        "notes": [
            "All five human labels, including person-group, are merged into person.",
            "A person-group crowd polygon becomes one person bounding box; individuals cannot be recovered from it.",
            "Bounding boxes are min/max envelopes of polygon vertices and are clamped to image bounds.",
            "The official test split has no public annotations; no test label TXT files are generated.",
        ],
    }
    write_text_atomic(
        output_root / "conversion_manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
    )


def print_summary(stats: dict[str, SplitStats], class_counts: Counter[str]) -> None:
    print("Conversion summary:")
    for split, split_stats in stats.items():
        print(
            f"  {split}: images={split_stats.images:,}, "
            f"labels={split_stats.label_files:,}, boxes={split_stats.boxes:,}, "
            f"negative_images={split_stats.negative_images:,}, "
            f"degenerate_skipped={split_stats.skipped_degenerate:,}"
        )
    print("Boxes by class:")
    for target in TARGET_CLASSES:
        name = str(target["name"])
        print(f"  {target['id']} {name}: {class_counts[name]:,}")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    dataset_root = resolved(args.dataset_root)
    output_root = resolved(args.output_root)

    validate_source_config(dataset_root)
    selected = discover_items(
        dataset_root, args.splits, args.max_images_per_split
    )
    print_plan(dataset_root, output_root, selected, args)
    if not args.execute:
        print("Dry run complete. Add --execute to create the dataset.")
        return 0

    ensure_safe_output(dataset_root, output_root, args.allow_existing)
    create_output_directories(output_root, selected)
    stats, class_counts = run_conversion(selected, output_root, args)
    write_metadata(dataset_root, output_root, args, stats, class_counts)
    print_summary(stats, class_counts)
    print(f"YOLO dataset created at: {output_root}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted by user", file=sys.stderr)
        raise SystemExit(130)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
