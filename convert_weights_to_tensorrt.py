"""Compatibility entry point for the manifest-aware TensorRT exporter.

Use ``convert_pipeline_to_tensorrt.py`` for new automation. This filename is
kept so deployments that used the older command continue to work.
"""

from __future__ import annotations

from convert_pipeline_to_tensorrt import main


if __name__ == "__main__":
    raise SystemExit(main())
