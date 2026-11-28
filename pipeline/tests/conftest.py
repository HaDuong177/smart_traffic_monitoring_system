from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest


@pytest.fixture
def make_video(tmp_path: Path) -> Callable[..., Path]:
    """Create a small deterministic MJPEG fixture that OpenCV can decode."""

    def _make(
        *,
        name: str = "input.avi",
        width: int = 96,
        height: int = 64,
        fps: float = 10.0,
        frames: int = 3,
    ) -> Path:
        path = tmp_path / name
        writer = cv2.VideoWriter(
            str(path),
            cv2.VideoWriter_fourcc(*"MJPG"),
            fps,
            (width, height),
        )
        if not writer.isOpened():
            pytest.skip("OpenCV build cannot create MJPEG test videos")
        for index in range(frames):
            image = np.zeros((height, width, 3), dtype=np.uint8)
            image[:, :, 0] = (index * 40) % 255
            cv2.rectangle(image, (10 + index, 12), (70 + index, 50), (0, 200, 0), 2)
            writer.write(image)
        writer.release()
        return path

    return _make
