from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
import convert_pipeline_to_tensorrt as trt  # noqa: E402


def _runtime() -> dict[str, object]:
    return {
        "python": "3.11.0",
        "ultralytics": "8.4.117",
        "torch": "2.9.0",
        "cuda": "13.0",
        "cudnn": "91000",
        "tensorrt": "10.14.1",
        "gpu": {
            "requested_device": "0",
            "index": 0,
            "name": "Test GPU",
            "compute_capability": "8.6",
            "total_memory_bytes": 8_000_000_000,
        },
    }


def _fake_spec(tmp_path: Path) -> trt.ExportSpec:
    source = tmp_path / "plate.pt"
    source.write_bytes(b"checkpoint")
    return trt.ExportSpec("plate", source, "plate.engine", imgsz=640, batch=8)


def test_manifest_validator_accepts_matching_pair_and_rejects_corruption(
    tmp_path: Path,
) -> None:
    spec = _fake_spec(tmp_path)
    engine = tmp_path / spec.target_name
    engine.write_bytes(b"engine")
    manifest = trt.build_manifest(
        spec,
        source_digest=trt.file_sha256(spec.source),
        engine_digest=trt.file_sha256(engine),
        engine_size=engine.stat().st_size,
        runtime=_runtime(),
        device="0",
        workspace=4.0,
        elapsed_seconds=1.25,
    )
    trt.manifest_path_for(engine).write_text(json.dumps(manifest), encoding="utf-8")

    trt.validate_engine_manifest(
        spec,
        output_dir=tmp_path,
        runtime=_runtime(),
        device="0",
        workspace=4.0,
    )

    engine.write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="artifact.sha256"):
        trt.validate_engine_manifest(
            spec,
            output_dir=tmp_path,
            runtime=_runtime(),
            device="0",
            workspace=4.0,
        )


def test_dry_run_does_not_create_output_or_load_gpu_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = _fake_spec(tmp_path)
    output_dir = tmp_path / "does-not-exist"
    monkeypatch.setattr(trt, "EXPORT_SPECS", {"plate": spec})
    monkeypatch.setattr(trt, "ROLE_ORDER", ("plate",))

    def fail_runtime(*args: object, **kwargs: object) -> None:
        raise AssertionError("dry-run imported the GPU runtime")

    monkeypatch.setattr(trt, "_runtime_metadata", fail_runtime)
    assert (
        trt.main(
            ["--dry-run", "--roles", "plate", "--output", str(output_dir)]
        )
        == 0
    )
    assert not output_dir.exists()


def test_all_role_cannot_be_mixed_with_individual_role() -> None:
    with pytest.raises(ValueError, match="cannot be combined"):
        trt._normalize_roles(["all", "plate"])


def test_singular_character_role_is_supported_and_deduplicated() -> None:
    assert trt._normalize_roles(["character", "characters"]) == ("characters",)
