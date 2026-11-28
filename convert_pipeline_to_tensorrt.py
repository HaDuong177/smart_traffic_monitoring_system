"""Build and validate TensorRT engines for ``pipeline``.

The exporter deliberately lives outside the runtime pipeline.  It never installs
packages: all TensorRT/Ultralytics dependencies must already be present in the
selected Python environment.  Use ``--dry-run`` to validate inputs and inspect
the exact export plan without importing the GPU runtime or creating files.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import time
from typing import Any, Iterable, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parent
WEIGHTS_DIR = PROJECT_ROOT / "weights"
ROLE_DIRECTORIES = {"object": "object", "plate": "plate", "characters": "character"}
MANIFEST_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ExportSpec:
    """One reproducible TensorRT export target."""

    role: str
    source: Path
    target_name: str
    imgsz: int
    batch: int

    @property
    def export_args(self) -> dict[str, Any]:
        return {
            "format": "engine",
            "half": True,
            "dynamic": True,
            "batch": self.batch,
            "imgsz": self.imgsz,
        }


EXPORT_SPECS: dict[str, ExportSpec] = {
    "plate": ExportSpec(
        role="plate",
        source=WEIGHTS_DIR / "plate" / "pt" / "plate__yolo11s_obb__licenseplates_bsd_bsv_320p.pt",
        target_name="plate__yolo11s_obb__licenseplates_bsd_bsv_320p.engine",
        imgsz=320,
        batch=8,
    ),
    "characters": ExportSpec(
        role="characters",
        source=WEIGHTS_DIR / "character" / "pt" / "character__yolo11l__plate_char_b16.pt",
        target_name="character__yolo11l__plate_char_b16.engine",
        imgsz=640,
        batch=8,
    ),
    "object": ExportSpec(
        role="object",
        source=WEIGHTS_DIR / "object" / "pt" / "object__yolo26l__coco80_1280p.pt",
        target_name="object__yolo26l__coco80_1280p.engine",
        imgsz=1280,
        batch=1,
    ),
    "object_mapillary": ExportSpec(
        role="object",
        source=WEIGHTS_DIR / "object" / "pt" / "object__yolo26l__mapillary6_1280p.pt",
        target_name="object__yolo26l__mapillary6_1280p.engine",
        imgsz=1280,
        batch=1,
    ),
}
ROLE_ORDER = tuple(EXPORT_SPECS)
ROLE_ALIASES = {"character": "characters", "object_coco": "object"}


def default_output_dir_for(spec: ExportSpec) -> Path:
    """Return the organized engine directory for a model role."""

    return WEIGHTS_DIR / ROLE_DIRECTORIES[spec.role] / "engine"


def file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Return a streaming SHA-256 digest without loading a model into RAM."""

    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_path_for(engine_path: Path) -> Path:
    """Return the sidecar manifest path for an engine artifact."""

    return engine_path.with_suffix(".manifest.json")


def _normalize_roles(raw_roles: Sequence[str]) -> tuple[str, ...]:
    if "all" in raw_roles:
        if len(raw_roles) != 1:
            raise ValueError("'all' cannot be combined with individual roles")
        return ROLE_ORDER
    # Preserve CLI order but never export the same artifact twice.  Accept the
    # singular spelling used colloquially for the ``characters`` config role.
    normalized = (ROLE_ALIASES.get(role, role) for role in raw_roles)
    return tuple(dict.fromkeys(normalized))


def _parse_cuda_device(device: str) -> int:
    normalized = str(device).strip().lower()
    if normalized.startswith("cuda:"):
        normalized = normalized.split(":", 1)[1]
    if not normalized.isdigit():
        raise ValueError("--device must be a CUDA index such as '0' or 'cuda:0'")
    return int(normalized)


def _runtime_metadata(device: str, *, need_exporter: bool) -> tuple[dict[str, Any], Any | None]:
    """Load an explicitly provisioned CUDA/TensorRT runtime.

    ``YOLO_AUTOINSTALL`` is forcibly disabled before importing Ultralytics so a
    missing dependency becomes a clear preflight error instead of a mutation of
    the active environment.
    """

    os.environ["YOLO_AUTOINSTALL"] = "false"
    try:
        import tensorrt  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "TensorRT Python runtime is not installed in this environment; "
            "activate the provisioned .venv and install it explicitly before export"
        ) from exc
    try:
        import torch
        import ultralytics
        from ultralytics import utils as ultralytics_utils
        from ultralytics.utils import checks as ultralytics_checks
    except ImportError as exc:
        raise RuntimeError(
            "PyTorch and Ultralytics must be installed explicitly before export"
        ) from exc

    # Also override already-imported module globals when this helper is called by
    # another Python process rather than through the standalone CLI.
    ultralytics_utils.AUTOINSTALL = False
    ultralytics_checks.AUTOINSTALL = False

    device_index = _parse_cuda_device(device)
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable; TensorRT export requires an NVIDIA GPU")
    if device_index >= torch.cuda.device_count():
        raise RuntimeError(
            f"CUDA device {device_index} does not exist; found {torch.cuda.device_count()} device(s)"
        )

    properties = torch.cuda.get_device_properties(device_index)
    capability = torch.cuda.get_device_capability(device_index)
    cudnn_version = torch.backends.cudnn.version()
    metadata = {
        "python": platform.python_version(),
        "ultralytics": str(ultralytics.__version__),
        "torch": str(torch.__version__),
        "cuda": str(torch.version.cuda) if torch.version.cuda is not None else None,
        "cudnn": str(cudnn_version) if cudnn_version is not None else None,
        "tensorrt": str(tensorrt.__version__),
        "gpu": {
            "requested_device": device,
            "index": device_index,
            "name": str(properties.name),
            "compute_capability": f"{capability[0]}.{capability[1]}",
            "total_memory_bytes": int(properties.total_memory),
        },
    }

    yolo_class: Any | None = None
    if need_exporter:
        from ultralytics import YOLO

        yolo_class = YOLO
    return metadata, yolo_class


def build_manifest(
    spec: ExportSpec,
    *,
    source_digest: str,
    engine_digest: str,
    engine_size: int,
    runtime: Mapping[str, Any],
    device: str,
    workspace: float,
    elapsed_seconds: float,
) -> dict[str, Any]:
    """Build the stable manifest wire format used by runtime validation."""

    source_stat = spec.source.stat()
    export_args = {
        **spec.export_args,
        "device": device,
        "workspace": workspace,
        "verbose": False,
    }
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "role": spec.role,
        "source": {
            "path": str(spec.source.resolve()),
            "name": spec.source.name,
            "size_bytes": int(source_stat.st_size),
            "sha256": source_digest,
        },
        "artifact": {
            "name": spec.target_name,
            "size_bytes": int(engine_size),
            "sha256": engine_digest,
        },
        "export": export_args,
        "runtime": dict(runtime),
        "elapsed_seconds": round(float(elapsed_seconds), 3),
    }


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _publish_artifacts(
    staged_engine: Path,
    staged_manifest: Path,
    target_engine: Path,
    target_manifest: Path,
    *,
    force: bool,
    staging_dir: Path,
) -> None:
    """Publish a matched engine/manifest pair with rollback on Python errors.

    Each individual replacement is atomic.  If a process dies between the two
    replacements, the manifest hash validation rejects the mismatched pair.
    """

    backups: dict[Path, Path] = {}
    published: list[Path] = []
    try:
        if not force:
            conflicts = [
                target
                for target in (target_engine, target_manifest)
                if target.exists()
            ]
            if conflicts:
                rendered = ", ".join(str(path) for path in conflicts)
                raise FileExistsError(
                    f"Artifact appeared after preflight and was not overwritten: {rendered}"
                )
        if force:
            for index, target in enumerate((target_engine, target_manifest)):
                if target.exists():
                    backup = staging_dir / f"backup-{index}-{target.name}"
                    os.replace(target, backup)
                    backups[target] = backup
        os.replace(staged_engine, target_engine)
        published.append(target_engine)
        os.replace(staged_manifest, target_manifest)
        published.append(target_manifest)
    except BaseException:
        for target in reversed(published):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        for target, backup in backups.items():
            if backup.exists():
                os.replace(backup, target)
        raise


def _preflight_specs(
    specs: Iterable[ExportSpec], output_dir: Path, *, force: bool
) -> dict[str, str]:
    """Validate every input and target before starting a potentially long build."""

    if output_dir.exists() and not output_dir.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {output_dir}")
    digests: dict[str, str] = {}
    errors: list[str] = []
    for spec in specs:
        if not spec.source.is_file():
            errors.append(f"missing source for {spec.role}: {spec.source}")
            continue
        if spec.source.suffix.lower() != ".pt":
            errors.append(f"source for {spec.role} is not a .pt checkpoint: {spec.source}")
            continue
        target = output_dir / spec.target_name
        manifest = manifest_path_for(target)
        if not force and (target.exists() or manifest.exists()):
            errors.append(
                f"target already exists for {spec.role}: {target} or {manifest}; use --force"
            )
        digests[spec.role] = file_sha256(spec.source)
    if errors:
        raise RuntimeError("Preflight failed:\n- " + "\n- ".join(errors))
    return digests


def export_one(
    spec: ExportSpec,
    *,
    output_dir: Path,
    source_digest: str,
    runtime: Mapping[str, Any],
    yolo_class: Any,
    device: str,
    workspace: float,
    force: bool,
) -> Path:
    """Export one checkpoint in a same-volume staging directory, then publish it."""

    target = output_dir / spec.target_name
    manifest_target = manifest_path_for(target)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(
        prefix=f".{target.stem}-", dir=output_dir
    ) as temporary:
        staging_dir = Path(temporary)
        staged_source = staging_dir / spec.source.name
        shutil.copy2(spec.source, staged_source)
        model = yolo_class(str(staged_source))
        export_args = {
            **spec.export_args,
            "device": device,
            "workspace": workspace,
            "verbose": False,
        }
        exported = Path(model.export(**export_args)).resolve()
        if not exported.is_file():
            raise RuntimeError(f"Ultralytics did not produce an engine file: {exported}")
        if exported.suffix.lower() != ".engine":
            raise RuntimeError(f"Unexpected export artifact type: {exported}")
        if exported.parent != staging_dir.resolve():
            raise RuntimeError(
                f"Exporter wrote outside the atomic staging directory: {exported}"
            )

        engine_digest = file_sha256(exported)
        engine_size = exported.stat().st_size
        elapsed = time.monotonic() - start
        manifest = build_manifest(
            spec,
            source_digest=source_digest,
            engine_digest=engine_digest,
            engine_size=engine_size,
            runtime=runtime,
            device=device,
            workspace=workspace,
            elapsed_seconds=elapsed,
        )
        staged_manifest = staging_dir / manifest_target.name
        _write_json(staged_manifest, manifest)
        _publish_artifacts(
            exported,
            staged_manifest,
            target,
            manifest_target,
            force=force,
            staging_dir=staging_dir,
        )
    return target


def validate_engine_manifest(
    spec: ExportSpec,
    *,
    output_dir: Path,
    runtime: Mapping[str, Any],
    device: str,
    workspace: float,
) -> None:
    """Reject stale, corrupt, differently-built, or incompatible engines."""

    engine = output_dir / spec.target_name
    manifest_path = manifest_path_for(engine)
    if not engine.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(
            f"Missing engine/manifest pair for {spec.role}: {engine}, {manifest_path}"
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Invalid manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise RuntimeError(f"Manifest root must be an object: {manifest_path}")

    failures: list[str] = []
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        failures.append("schema_version")
    if manifest.get("role") != spec.role:
        failures.append("role")
    source = manifest.get("source")
    artifact = manifest.get("artifact")
    export = manifest.get("export")
    recorded_runtime = manifest.get("runtime")
    if not isinstance(source, dict) or source.get("sha256") != file_sha256(spec.source):
        failures.append("source.sha256")
    elif source.get("size_bytes") != spec.source.stat().st_size:
        failures.append("source.size_bytes")
    if not isinstance(artifact, dict) or artifact.get("name") != spec.target_name:
        failures.append("artifact.name")
    elif artifact.get("sha256") != file_sha256(engine):
        failures.append("artifact.sha256")
    elif artifact.get("size_bytes") != engine.stat().st_size:
        failures.append("artifact.size_bytes")

    expected_export = {
        **spec.export_args,
        "device": device,
        "workspace": workspace,
        "verbose": False,
    }
    if export != expected_export:
        failures.append("export")

    compatibility_keys = ("python", "ultralytics", "torch", "cuda", "cudnn", "tensorrt")
    if not isinstance(recorded_runtime, dict):
        failures.append("runtime")
    else:
        for key in compatibility_keys:
            if recorded_runtime.get(key) != runtime.get(key):
                failures.append(f"runtime.{key}")
        recorded_gpu = recorded_runtime.get("gpu")
        current_gpu = runtime.get("gpu")
        for key in ("index", "name", "compute_capability"):
            if not isinstance(recorded_gpu, dict) or not isinstance(current_gpu, dict):
                failures.append("runtime.gpu")
                break
            if recorded_gpu.get(key) != current_gpu.get(key):
                failures.append(f"runtime.gpu.{key}")
    if failures:
        raise RuntimeError(
            f"Incompatible TensorRT artifact for {spec.role}; mismatched: "
            + ", ".join(dict.fromkeys(failures))
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--roles",
        nargs="+",
        choices=(*ROLE_ORDER, *ROLE_ALIASES, "all"),
        default=["all"],
        help="Model roles to export/validate (default: all)",
    )
    parser.add_argument(
        "--output",
        "--output-dir",
        dest="output_dir",
        type=Path,
        default=None,
        help=(
            "Override engine directory for every selected role. By default, "
            "each engine is written to weights/<model>/engine."
        ),
    )
    parser.add_argument("--device", default="0", help="CUDA device index (default: 0)")
    parser.add_argument(
        "--workspace",
        type=float,
        default=1.0,
        help=(
            "TensorRT workspace limit in GiB (default: 1, chosen for the "
            "8 GiB RTX 3060 Ti)"
        ),
    )
    parser.add_argument(
        "--force", action="store_true", help="Atomically replace existing artifacts"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print the plan without importing GPU libraries or writing files",
    )
    mode.add_argument(
        "--validate",
        action="store_true",
        help="Validate existing engines, manifests, hashes, build args, and GPU/runtime compatibility",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        roles = _normalize_roles(args.roles)
        if args.workspace <= 0:
            raise ValueError("--workspace must be greater than zero")
        _parse_cuda_device(args.device)
        specs = tuple(EXPORT_SPECS[role] for role in roles)
        output_override = (
            args.output_dir.expanduser().resolve(strict=False)
            if args.output_dir is not None
            else None
        )
        output_dirs = {
            role: output_override or default_output_dir_for(spec).resolve(strict=False)
            for role, spec in zip(roles, specs)
        }

        if args.validate:
            runtime, _ = _runtime_metadata(args.device, need_exporter=False)
            for role, spec in zip(roles, specs):
                output_dir = output_dirs[role]
                validate_engine_manifest(
                    spec,
                    output_dir=output_dir,
                    runtime=runtime,
                    device=args.device,
                    workspace=args.workspace,
                )
                print(f"VALID {spec.role}: {output_dir / spec.target_name}")
            return 0

        # A dry run is read-only: existing targets are reported in the plan but
        # are not a reason to reject source/config validation.
        source_digests: dict[str, str] = {}
        for role, spec in zip(roles, specs):
            digest_by_model_role = _preflight_specs(
                (spec,),
                output_dirs[role],
                force=bool(args.force or args.dry_run),
            )
            # Selection names are unique even when two specs share the runtime
            # role "object" (COCO and Mapillary).
            source_digests[role] = digest_by_model_role[spec.role]
        if args.dry_run:
            print(f"DRY RUN - weights root: {WEIGHTS_DIR.resolve()}")
            for role, spec in zip(roles, specs):
                output_dir = output_dirs[role]
                plan = {
                    "role": spec.role,
                    "source": str(spec.source.resolve()),
                    "source_sha256": source_digests[role],
                    "target": str((output_dir / spec.target_name).resolve()),
                    "manifest": str(manifest_path_for(output_dir / spec.target_name).resolve()),
                    "target_exists": (output_dir / spec.target_name).exists(),
                    "manifest_exists": manifest_path_for(
                        output_dir / spec.target_name
                    ).exists(),
                    "export": {
                        **spec.export_args,
                        "device": args.device,
                        "workspace": args.workspace,
                        "verbose": False,
                    },
                }
                print(json.dumps(plan, ensure_ascii=False, sort_keys=True))
            return 0

        for output_dir in set(output_dirs.values()):
            output_dir.mkdir(parents=True, exist_ok=True)
        runtime, yolo_class = _runtime_metadata(args.device, need_exporter=True)
        assert yolo_class is not None
        for role, spec in zip(roles, specs):
            output_dir = output_dirs[role]
            print(
                f"EXPORT {spec.role}: {spec.source.name} -> {spec.target_name} "
                f"(imgsz={spec.imgsz}, dynamic=True, batch={spec.batch}, FP16)"
            )
            target = export_one(
                spec,
                output_dir=output_dir,
                source_digest=source_digests[role],
                runtime=runtime,
                yolo_class=yolo_class,
                device=args.device,
                workspace=args.workspace,
                force=args.force,
            )
            size_mb = target.stat().st_size / (1024 * 1024)
            print(f"READY {spec.role}: {target} ({size_mb:.1f} MiB)")
        return 0
    except (FileNotFoundError, NotADirectoryError, OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
