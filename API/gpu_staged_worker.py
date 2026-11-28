"""Reusable three-stage worker for download, GPU inference, and publishing.

The worker deliberately owns exactly one inference thread.  The pipeline is
constructed in that thread, used for every submitted item, and destroyed only
when the worker stops.  Preparation and publishing use stage objects created
inside their respective threads, which keeps network sessions thread-local.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import queue
import threading
import time
import traceback
from typing import Any, Callable, Generic, Iterator, TypeVar


InputT = TypeVar("InputT")
PreparedT = TypeVar("PreparedT")
ArtifactT = TypeVar("ArtifactT")
PipelineT = TypeVar("PipelineT")


_STOP = object()


@dataclass(frozen=True, slots=True)
class JobOutcome(Generic[InputT]):
    """Terminal result for one submitted item."""

    item: InputT
    success: bool
    stage: str
    result: Any = None
    error: BaseException | None = None
    status_error: BaseException | None = None


@dataclass(frozen=True, slots=True)
class _PreparedEnvelope(Generic[InputT, PreparedT]):
    item: InputT
    prepared: PreparedT


@dataclass(frozen=True, slots=True)
class _ArtifactEnvelope(Generic[InputT, ArtifactT]):
    item: InputT
    artifact: ArtifactT


@dataclass(frozen=True, slots=True)
class _FailureEnvelope(Generic[InputT]):
    item: InputT
    stage: str
    error: BaseException


@contextmanager
def _managed_stage(factory: Callable[[], Any]) -> Iterator[Any]:
    """Create a lane-owned stage and close it without prescribing its type."""

    stage = factory()
    enter = getattr(stage, "__enter__", None)
    if callable(enter):
        entered = enter()
        try:
            yield entered
        finally:
            stage.__exit__(None, None, None)
        return

    try:
        yield stage
    finally:
        close = getattr(stage, "close", None)
        if callable(close):
            close()


class StagedGpuWorker(Generic[InputT, PreparedT, ArtifactT, PipelineT]):
    """Run one prepare lane, one persistent GPU lane, and one publish lane.

    ``prepare_stage_factory`` must return an object exposing ``prepare(item)``.
    ``publish_stage_factory`` must return an object exposing
    ``publish(artifact)``.  Either object may expose
    ``mark_failed(item, error, stage=...)``; it is called from that object's
    owning lane on failures that need an external terminal status.
    """

    def __init__(
        self,
        *,
        prepare_stage_factory: Callable[[], Any],
        pipeline_factory: Callable[[], PipelineT],
        infer: Callable[[PipelineT, PreparedT], ArtifactT],
        publish_stage_factory: Callable[[], Any],
        input_queue_size: int = 1,
        ready_queue_size: int = 1,
        publish_queue_size: int = 2,
        item_key: Callable[[InputT], Any] | None = None,
    ) -> None:
        for name, value in (
            ("input_queue_size", input_queue_size),
            ("ready_queue_size", ready_queue_size),
            ("publish_queue_size", publish_queue_size),
        ):
            if value < 1:
                raise ValueError(f"{name} must be >= 1")

        self._prepare_stage_factory = prepare_stage_factory
        self._pipeline_factory = pipeline_factory
        self._infer = infer
        self._publish_stage_factory = publish_stage_factory
        self._item_key = item_key or (lambda item: item)

        self._input_queue: queue.Queue[Any] = queue.Queue(input_queue_size)
        self._ready_queue: queue.Queue[Any] = queue.Queue(ready_queue_size)
        self._publish_queue: queue.Queue[Any] = queue.Queue(publish_queue_size)
        self._outcomes: queue.Queue[JobOutcome[InputT]] = queue.Queue()

        self._state_lock = threading.Lock()
        self._submit_lock = threading.Lock()
        self._startup_event = threading.Event()
        self._prepare_startup_event = threading.Event()
        self._publish_startup_event = threading.Event()
        self._threads: dict[str, threading.Thread] = {}
        self._active: dict[str, Any | None] = {
            "prepare": None,
            "inference": None,
            "publish": None,
        }
        self._gpu_state = "stopped"
        self._startup_error: BaseException | None = None
        self._prepare_startup_error: BaseException | None = None
        self._publish_startup_error: BaseException | None = None
        self._started = False
        self._submissions_closed = False

    @property
    def is_alive(self) -> bool:
        return any(thread.is_alive() for thread in self._threads.values())

    def start(self, *, startup_timeout: float | None = None) -> None:
        """Load the pipeline in the GPU thread, then start both network lanes."""

        with self._state_lock:
            if self._started:
                return
            self._started = True
            self._gpu_state = "loading"

        gpu_thread = threading.Thread(
            target=self._inference_loop,
            name="gpu-staged-inference",
            daemon=True,
        )
        self._threads["inference"] = gpu_thread
        gpu_thread.start()
        if not self._startup_event.wait(timeout=startup_timeout):
            raise TimeoutError("Timed out while loading the persistent GPU pipeline")
        if self._startup_error is not None:
            raise RuntimeError("Could not load the persistent GPU pipeline") from self._startup_error

        publish_thread = threading.Thread(
            target=self._publish_loop,
            name="gpu-staged-publish",
            daemon=True,
        )
        self._threads["publish"] = publish_thread
        publish_thread.start()
        if not self._publish_startup_event.wait(timeout=startup_timeout):
            self._ready_queue.put(_STOP)
            raise TimeoutError("Timed out while starting the publish lane")
        if self._publish_startup_error is not None:
            self._ready_queue.put(_STOP)
            gpu_thread.join(timeout=5.0)
            raise RuntimeError("Could not start the publish lane") from self._publish_startup_error

        prepare_thread = threading.Thread(
            target=self._prepare_loop,
            name="gpu-staged-prepare",
            daemon=True,
        )
        self._threads["prepare"] = prepare_thread
        prepare_thread.start()
        if not self._prepare_startup_event.wait(timeout=startup_timeout):
            self._ready_queue.put(_STOP)
            raise TimeoutError("Timed out while starting the prepare lane")
        if self._prepare_startup_error is not None:
            self._ready_queue.put(_STOP)
            gpu_thread.join(timeout=5.0)
            publish_thread.join(timeout=5.0)
            raise RuntimeError("Could not start the prepare lane") from self._prepare_startup_error

    def submit(self, item: InputT, *, timeout: float | None = None) -> None:
        """Submit one item, applying backpressure before the prepare lane."""

        with self._submit_lock:
            if not self._started:
                raise RuntimeError("Worker has not been started")
            if self._startup_error is not None:
                raise RuntimeError("GPU pipeline failed during startup") from self._startup_error
            if self._submissions_closed:
                raise RuntimeError("Worker is no longer accepting submissions")
            self._input_queue.put(item, timeout=timeout)

    def close_submissions(self) -> None:
        """Stop accepting items and drain every already submitted item."""

        with self._submit_lock:
            if not self._started or self._submissions_closed:
                return
            self._submissions_closed = True
            if self._startup_error is None:
                self._input_queue.put(_STOP)

    def join(self, timeout: float | None = None) -> bool:
        """Wait for all lanes.  Return ``False`` if *timeout* expires."""

        deadline = None if timeout is None else time.monotonic() + timeout
        for lane in ("prepare", "inference", "publish"):
            thread = self._threads.get(lane)
            if thread is None:
                continue
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            thread.join(timeout=remaining)
        return not self.is_alive

    def shutdown(self, *, timeout: float | None = None) -> bool:
        """Gracefully stop intake and drain all stages."""

        self.close_submissions()
        return self.join(timeout=timeout)

    def get_outcome(self, timeout: float | None = None) -> JobOutcome[InputT]:
        return self._outcomes.get(timeout=timeout)

    def get_outcome_nowait(self) -> JobOutcome[InputT]:
        return self._outcomes.get_nowait()

    def snapshot(self) -> dict[str, Any]:
        """Return thread-safe health and queue state for CLI/API monitoring."""

        with self._state_lock:
            active = dict(self._active)
            gpu_state = self._gpu_state
        return {
            "worker_alive": self.is_alive,
            "gpu_state": gpu_state,
            "active_jobs": active,
            "queue_depths": {
                "input": self._input_queue.qsize(),
                "ready_for_inference": self._ready_queue.qsize(),
                "ready_for_publish": self._publish_queue.qsize(),
            },
        }

    def _set_active(self, lane: str, item: InputT | None) -> None:
        value = None if item is None else self._item_key(item)
        with self._state_lock:
            self._active[lane] = value

    @staticmethod
    def _mark_failed(stage_owner: Any, item: InputT, error: BaseException, stage: str) -> BaseException | None:
        callback = getattr(stage_owner, "mark_failed", None)
        if not callable(callback):
            return None
        try:
            callback(item, error, stage=stage)
        except BaseException as status_error:
            traceback.print_exc()
            return status_error
        return None

    def _prepare_loop(self) -> None:
        try:
            with _managed_stage(self._prepare_stage_factory) as stage:
                self._prepare_startup_event.set()
                while True:
                    item = self._input_queue.get()
                    if item is _STOP:
                        self._ready_queue.put(_STOP)
                        return
                    self._set_active("prepare", item)
                    try:
                        prepared = stage.prepare(item)
                    except BaseException as exc:
                        traceback.print_exc()
                        status_error = self._mark_failed(stage, item, exc, "prepare")
                        self._outcomes.put(
                            JobOutcome(
                                item=item,
                                success=False,
                                stage="prepare",
                                error=exc,
                                status_error=status_error,
                            )
                        )
                    else:
                        self._ready_queue.put(_PreparedEnvelope(item, prepared))
                    finally:
                        self._set_active("prepare", None)
        except BaseException as exc:
            # A stage-construction/login failure is service-fatal because no job
            # can be prepared safely with a missing authenticated owner.
            if not self._prepare_startup_event.is_set():
                self._prepare_startup_error = exc
                self._prepare_startup_event.set()
            traceback.print_exc()
            self._ready_queue.put(_STOP)

    def _inference_loop(self) -> None:
        try:
            pipeline = self._pipeline_factory()
        except BaseException as exc:
            with self._state_lock:
                self._startup_error = exc
                self._gpu_state = "failed"
            self._startup_event.set()
            traceback.print_exc()
            return

        with self._state_lock:
            self._gpu_state = "ready"
        self._startup_event.set()

        try:
            while True:
                envelope = self._ready_queue.get()
                if envelope is _STOP:
                    self._publish_queue.put(_STOP)
                    return
                self._set_active("inference", envelope.item)
                with self._state_lock:
                    self._gpu_state = "running"
                try:
                    artifact = self._infer(pipeline, envelope.prepared)
                except BaseException as exc:
                    traceback.print_exc()
                    self._publish_queue.put(
                        _FailureEnvelope(envelope.item, "inference", exc)
                    )
                else:
                    self._publish_queue.put(
                        _ArtifactEnvelope(envelope.item, artifact)
                    )
                finally:
                    self._set_active("inference", None)
                    with self._state_lock:
                        self._gpu_state = "ready"
        finally:
            with self._state_lock:
                self._gpu_state = "stopped"

    def _publish_loop(self) -> None:
        try:
            with _managed_stage(self._publish_stage_factory) as stage:
                self._publish_startup_event.set()
                while True:
                    envelope = self._publish_queue.get()
                    if envelope is _STOP:
                        return
                    self._set_active("publish", envelope.item)
                    try:
                        if isinstance(envelope, _FailureEnvelope):
                            status_error = self._mark_failed(
                                stage,
                                envelope.item,
                                envelope.error,
                                envelope.stage,
                            )
                            self._outcomes.put(
                                JobOutcome(
                                    item=envelope.item,
                                    success=False,
                                    stage=envelope.stage,
                                    error=envelope.error,
                                    status_error=status_error,
                                )
                            )
                            continue

                        try:
                            result = stage.publish(envelope.artifact)
                        except BaseException as exc:
                            traceback.print_exc()
                            status_error = self._mark_failed(
                                stage, envelope.item, exc, "publish"
                            )
                            self._outcomes.put(
                                JobOutcome(
                                    item=envelope.item,
                                    success=False,
                                    stage="publish",
                                    error=exc,
                                    status_error=status_error,
                                )
                            )
                        else:
                            self._outcomes.put(
                                JobOutcome(
                                    item=envelope.item,
                                    success=True,
                                    stage="completed",
                                    result=result,
                                )
                            )
                    finally:
                        self._set_active("publish", None)
        except BaseException as exc:
            if not self._publish_startup_event.is_set():
                self._publish_startup_error = exc
                self._publish_startup_event.set()
            traceback.print_exc()


__all__ = ["JobOutcome", "StagedGpuWorker"]
