from __future__ import annotations

from argparse import Namespace
from dataclasses import dataclass
import threading
import time

import pytest

from API.gpu_staged_worker import StagedGpuWorker
from API.process_video_api_gpu import (
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_PIPELINE_LOCK,
    PIPELINE_PACKAGE_NAME,
    VideoPlatePipeline,
    _list_selected,
    build_parser,
)
from API.api_common import PendingVideo


@dataclass(frozen=True)
class Prepared:
    value: int


class PrepareStage:
    def __init__(self, failures: list[tuple[int, str]]) -> None:
        self.failures = failures

    def prepare(self, item: int) -> Prepared:
        return Prepared(item)

    def mark_failed(self, item: int, error: BaseException, *, stage: str) -> None:
        self.failures.append((item, stage))


class PublishStage:
    def __init__(
        self,
        *,
        publish_started: threading.Event,
        allow_publish: threading.Event,
        failures: list[tuple[int, str]],
        block_first: bool,
    ) -> None:
        self.publish_started = publish_started
        self.allow_publish = allow_publish
        self.failures = failures
        self.block_first = block_first

    def publish(self, artifact: int) -> dict[str, int]:
        if artifact == 1 and self.block_first:
            self.publish_started.set()
            if not self.allow_publish.wait(timeout=3.0):
                raise TimeoutError("test did not release publisher")
        return {"item": artifact}

    def mark_failed(self, item: int, error: BaseException, *, stage: str) -> None:
        self.failures.append((item, stage))


def test_parser_defaults_to_new_output_watch_interval_and_no_crops() -> None:
    args = build_parser().parse_args([])
    assert args.watch is False
    assert args.poll_interval == 2.0
    assert args.max_videos is None
    assert args.save_crops is False
    assert args.save_video is False
    assert DEFAULT_OUTPUT_ROOT.name == "api_pipeline_gpu"
    assert DEFAULT_PIPELINE_LOCK.parent.name == "api_pipeline"


def test_gpu_entrypoint_loads_the_copied_pipeline_under_unique_package() -> None:
    assert VideoPlatePipeline.__module__ == f"{PIPELINE_PACKAGE_NAME}.pipeline"


def test_media_record_id_is_found_without_guessing_pending_page() -> None:
    other = PendingVideo(
        media_recordid=1,
        file_name="other.mp4",
        video_url="http://example.invalid/other.mp4",
        cameraid=1,
    )
    target = PendingVideo(
        media_recordid=225733,
        file_name="target.mp4",
        video_url="http://example.invalid/target.mp4",
        cameraid=1,
    )

    class Client:
        def __init__(self) -> None:
            self.calls: list[tuple[int, int]] = []

        def list_pending(self, **kwargs: object):
            limit = int(kwargs["limit"])
            page = int(kwargs["page"])
            self.calls.append((limit, page))
            videos = [target] if page == 2 else [other] * limit
            return videos, {"matched_records": 2000}

    client = Client()
    args = Namespace(
        camera_id=None,
        limit=20,
        page=99,
        start_time=None,
        end_time=None,
        media_record_id=225733,
    )

    assert _list_selected(client, args, maximum=1) == [target]
    assert client.calls == [(1000, 1), (1000, 2)]


def test_publish_one_overlaps_inference_two_and_pipeline_loads_once() -> None:
    publish_started = threading.Event()
    allow_publish = threading.Event()
    second_inference_started = threading.Event()
    failures: list[tuple[int, str]] = []
    lock = threading.Lock()
    pipeline_loads = 0
    active_gpu_calls = 0
    max_gpu_calls = 0

    def pipeline_factory() -> object:
        nonlocal pipeline_loads
        pipeline_loads += 1
        return object()

    def infer(pipeline: object, prepared: Prepared) -> int:
        nonlocal active_gpu_calls, max_gpu_calls
        with lock:
            active_gpu_calls += 1
            max_gpu_calls = max(max_gpu_calls, active_gpu_calls)
        try:
            if prepared.value == 2:
                second_inference_started.set()
            time.sleep(0.03)
            return prepared.value
        finally:
            with lock:
                active_gpu_calls -= 1

    worker = StagedGpuWorker[int, Prepared, int, object](
        prepare_stage_factory=lambda: PrepareStage(failures),
        pipeline_factory=pipeline_factory,
        infer=infer,
        publish_stage_factory=lambda: PublishStage(
            publish_started=publish_started,
            allow_publish=allow_publish,
            failures=failures,
            block_first=True,
        ),
        input_queue_size=1,
        ready_queue_size=1,
        publish_queue_size=2,
    )
    worker.start()
    worker.submit(1)
    worker.submit(2)
    worker.close_submissions()

    assert publish_started.wait(timeout=2.0)
    # Upload/submit for job 1 is still blocked here.  The GPU lane must already
    # be able to consume job 2 independently.
    assert second_inference_started.wait(timeout=2.0)
    assert allow_publish.is_set() is False
    allow_publish.set()
    assert worker.join(timeout=3.0)

    outcomes = [worker.get_outcome(timeout=0.5) for _ in range(2)]
    assert [outcome.item for outcome in outcomes] == [1, 2]
    assert all(outcome.success for outcome in outcomes)
    assert pipeline_loads == 1
    assert max_gpu_calls == 1
    assert failures == []


def test_inference_failure_is_terminal_and_does_not_block_next_job() -> None:
    publish_started = threading.Event()
    allow_publish = threading.Event()
    failures: list[tuple[int, str]] = []

    def infer(pipeline: object, prepared: Prepared) -> int:
        if prepared.value == 1:
            raise ValueError("bad video")
        return prepared.value

    worker = StagedGpuWorker[int, Prepared, int, object](
        prepare_stage_factory=lambda: PrepareStage(failures),
        pipeline_factory=object,
        infer=infer,
        publish_stage_factory=lambda: PublishStage(
            publish_started=publish_started,
            allow_publish=allow_publish,
            failures=failures,
            block_first=False,
        ),
    )
    worker.start()
    worker.submit(1)
    worker.submit(2)
    worker.close_submissions()
    assert worker.join(timeout=3.0)

    first = worker.get_outcome(timeout=0.5)
    second = worker.get_outcome(timeout=0.5)
    assert (first.item, first.success, first.stage) == (1, False, "inference")
    assert isinstance(first.error, ValueError)
    assert (second.item, second.success, second.stage) == (2, True, "completed")
    assert failures == [(1, "inference")]


def test_network_stage_factories_and_calls_stay_on_their_lane_threads() -> None:
    calls: list[tuple[str, str]] = []
    calls_lock = threading.Lock()

    class OwnedPrepare:
        def __init__(self) -> None:
            with calls_lock:
                calls.append(("prepare_factory", threading.current_thread().name))

        def prepare(self, item: int) -> Prepared:
            with calls_lock:
                calls.append(("prepare", threading.current_thread().name))
            return Prepared(item)

    class OwnedPublish:
        def __init__(self) -> None:
            with calls_lock:
                calls.append(("publish_factory", threading.current_thread().name))

        def publish(self, artifact: int) -> int:
            with calls_lock:
                calls.append(("publish", threading.current_thread().name))
            return artifact

    worker = StagedGpuWorker[int, Prepared, int, object](
        prepare_stage_factory=OwnedPrepare,
        pipeline_factory=object,
        infer=lambda pipeline, prepared: prepared.value,
        publish_stage_factory=OwnedPublish,
    )
    worker.start()
    worker.submit(7)
    worker.close_submissions()
    assert worker.join(timeout=3.0)
    assert worker.get_outcome(timeout=0.5).success

    by_action = dict(calls)
    assert by_action["prepare_factory"] == "gpu-staged-prepare"
    assert by_action["prepare"] == "gpu-staged-prepare"
    assert by_action["publish_factory"] == "gpu-staged-publish"
    assert by_action["publish"] == "gpu-staged-publish"


def test_publish_lane_startup_failure_prevents_job_intake() -> None:
    def fail_publish_stage() -> object:
        raise RuntimeError("login failed")

    worker = StagedGpuWorker[int, Prepared, int, object](
        prepare_stage_factory=lambda: PrepareStage([]),
        pipeline_factory=object,
        infer=lambda pipeline, prepared: prepared.value,
        publish_stage_factory=fail_publish_stage,
    )

    with pytest.raises(RuntimeError, match="publish lane"):
        worker.start(startup_timeout=1.0)

    assert worker.join(timeout=2.0)
