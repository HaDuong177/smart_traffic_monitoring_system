"""Validate a fresh clone before inference or TensorRT export."""

from __future__ import annotations

import argparse
from hashlib import sha256
import importlib
import json
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "weights" / "manifest.json"
DEPENDENCIES = ("cv2", "numpy", "yaml", "ultralytics")
EXPECTED_TORCH = "2.6.0+cu124"
EXPECTED_TORCHVISION = "0.21.0+cu124"
EXPECTED_CUDA = "12.4"


def digest(path: Path) -> str:
    result = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            result.update(chunk)
    return result.hexdigest()


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minimal", action="store_true")
    parser.add_argument("--skip-hash", action="store_true")
    args = parser.parse_args()
    errors = 0

    if not ((3, 11) <= sys.version_info[:2] < (3, 13)):
        fail(f"Python 3.11/3.12 required, got {sys.version.split()[0]}")
        errors += 1

    for module_name in DEPENDENCIES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:  # pragma: no cover - diagnostic script
            fail(f"cannot import {module_name}: {exc}")
            errors += 1

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    for item in manifest["weights"]:
        path = REPO_ROOT / "weights" / item["file"]
        if not path.is_file():
            fail(f"missing model: {path.relative_to(REPO_ROOT)}")
            errors += 1
            continue
        header = path.read_bytes()[:128]
        if header.startswith(b"version https://git-lfs.github.com/spec"):
            fail(f"Git LFS object not downloaded: {path.relative_to(REPO_ROOT)}")
            errors += 1
            continue
        if path.stat().st_size != item["bytes"]:
            fail(f"size mismatch: {path.relative_to(REPO_ROOT)}")
            errors += 1
        if not args.skip_hash and digest(path).lower() != item["sha256"].lower():
            fail(f"SHA-256 mismatch: {path.relative_to(REPO_ROOT)}")
            errors += 1

    package_root = REPO_ROOT / ("pipeline_minimal" if args.minimal else "pipeline")
    config_path = package_root / "configs" / "default.yaml"
    sys.path.insert(0, str(package_root / "src"))
    try:
        from plate_pipeline.config import load_config

        config = load_config(config_path)
        validate = getattr(config, "validate_files", None)
        if callable(validate):
            validate(require_models=True, require_tracker=True)
    except Exception as exc:
        fail(f"default config is not runnable: {exc}")
        errors += 1

    try:
        import torch
        import torchvision

        cuda_available = bool(torch.cuda.is_available())
        print(
            f"Python={sys.version.split()[0]} torch={torch.__version__} "
            f"torch_CUDA={torch.version.cuda} CUDA_available={cuda_available}"
        )
        if not cuda_available:
            fail(
                "PyTorch cannot access an NVIDIA GPU. Check the NVIDIA driver."
            )
            errors += 1
        if torch.__version__ != EXPECTED_TORCH:
            fail(
                f"PyTorch version mismatch: expected {EXPECTED_TORCH}, "
                f"got {torch.__version__}"
            )
            errors += 1
        if torchvision.__version__ != EXPECTED_TORCHVISION:
            fail(
                f"torchvision version mismatch: expected {EXPECTED_TORCHVISION}, "
                f"got {torchvision.__version__}"
            )
            errors += 1
        if torch.version.cuda != EXPECTED_CUDA:
            fail(
                f"PyTorch CUDA mismatch: expected {EXPECTED_CUDA}, "
                f"got {torch.version.cuda or 'CPU-only'}"
            )
            errors += 1
    except Exception as exc:  # pragma: no cover - diagnostic script
        fail(f"cannot import torch: {exc}")
        errors += 1

    if errors:
        fail(f"preflight failed with {errors} error(s)")
        return 1
    print("Preflight OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

