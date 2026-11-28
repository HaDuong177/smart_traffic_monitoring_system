from pathlib import Path

import pytest

from API.api_common import (
    AiApiClient,
    PendingVideo,
    PipelineBusyError,
    pipeline_execution_lock,
)


def test_pipeline_lock_rejects_a_second_holder(tmp_path: Path) -> None:
    lock_path = tmp_path / "pipeline.lock"
    with pipeline_execution_lock(lock_path, wait=False):
        with pytest.raises(PipelineBusyError):
            with pipeline_execution_lock(lock_path, wait=False):
                pass


def test_download_video_reuses_nonempty_cached_file(tmp_path: Path) -> None:
    destination = tmp_path / "cached.mp4"
    destination.write_bytes(b"existing video")
    video = PendingVideo(
        media_recordid=123,
        file_name=destination.name,
        video_url="http://example.invalid/cached.mp4",
        cameraid=None,
    )
    client = AiApiClient(
        "http://example.invalid",
        username="user",
        password="password",
    )

    class FailIfRequested:
        def get(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("HTTP must not be used when a cached video exists")

    client.session = FailIfRequested()  # type: ignore[assignment]

    assert client.download_video(video, destination) == destination
    assert destination.read_bytes() == b"existing video"
