"""GPU-fed API worker backed by the ``pipeline`` package.

The worker keeps one model bundle in VRAM and overlaps download, inference,
and result publication across videos.
"""

from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
from dataclasses import dataclass
import importlib
import importlib.util
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any, Mapping, Sequence

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_ROOT = PROJECT_ROOT / "pipeline"
PIPELINE_PACKAGE_ROOT = PIPELINE_ROOT / "src" / "plate_pipeline"
PIPELINE_PACKAGE_NAME = "_active_plate_pipeline"
TENSORRT_TOOL_PATH = PROJECT_ROOT / "convert_pipeline_to_tensorrt.py"


def _load_pipeline_package() -> Any:
    """Load the active pipeline under an unambiguous private package name.

    Loading by file location prevents an unrelated installed package named
    ``plate_pipeline`` from being selected through ``sys.modules``.
    """

    cached = sys.modules.get(PIPELINE_PACKAGE_NAME)
    if cached is not None:
        return cached
    init_path = PIPELINE_PACKAGE_ROOT / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        PIPELINE_PACKAGE_NAME,
        init_path,
        submodule_search_locations=[str(PIPELINE_PACKAGE_ROOT)],
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load GPU pipeline package from {init_path}")
    package = importlib.util.module_from_spec(spec)
    sys.modules[PIPELINE_PACKAGE_NAME] = package
    try:
        spec.loader.exec_module(package)
    except BaseException:
        sys.modules.pop(PIPELINE_PACKAGE_NAME, None)
        raise
    return package


_pipeline_package = _load_pipeline_package()
load_config = _pipeline_package.load_config
VideoPlatePipeline = _pipeline_package.VideoPlatePipeline
YoloModelBundle = importlib.import_module(
    f"{PIPELINE_PACKAGE_NAME}.models"
).YoloModelBundle


def _load_tensorrt_tool() -> Any:
    """Load the local engine validator without relying on the working directory."""

    module_name = "_active_pipeline_tensorrt_tool"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, TENSORRT_TOOL_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load TensorRT validator from {TENSORRT_TOOL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def validate_configured_engines(config: Any) -> None:
    """Fail before model loading when an engine/manifest pair is stale."""

    configured = {
        role: Path(getattr(config.models, role))
        for role in ("object", "plate", "characters")
        if Path(getattr(config.models, role)).suffix.lower() == ".engine"
    }
    if not configured:
        return

    tool = _load_tensorrt_tool()
    canonical_device = str(tool._parse_cuda_device(str(config.runtime.device)))
    runtime, _ = tool._runtime_metadata(
        canonical_device,
        need_exporter=False,
    )
    for role, engine_path in configured.items():
        spec = tool.EXPORT_SPECS[role]
        if engine_path.name != spec.target_name:
            raise RuntimeError(
                f"Configured {role} engine has unsupported artifact name: "
                f"{engine_path.name}; expected {spec.target_name}"
            )
        manifest_path = tool.manifest_path_for(engine_path)
        if not manifest_path.is_file():
            raise FileNotFoundError(
                f"TensorRT manifest is missing for {role}: {manifest_path}"
            )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        export = manifest.get("export") if isinstance(manifest, dict) else None
        workspace = export.get("workspace") if isinstance(export, dict) else None
        if isinstance(workspace, bool) or not isinstance(workspace, (int, float)):
            raise RuntimeError(
                f"TensorRT manifest has no valid export.workspace: {manifest_path}"
            )
        tool.validate_engine_manifest(
            spec,
            output_dir=engine_path.parent,
            runtime=runtime,
            device=canonical_device,
            workspace=float(workspace),
        )


try:  # Package import during tests.
    from API.gpu_staged_worker import JobOutcome, StagedGpuWorker
    from API.local_ai_api import (
        JobCreate,
        JobStore,
        LocalApiSettings,
        normalize_video_url,
        safe_video_filename,
    )
    from API.api_common import (
        API_PASSWORD,
        API_USERNAME,
        DEFAULT_BASE_URL,
        AiApiClient,
        ApiError,
        ConsoleProgress,
        PendingVideo,
        PipelineBusyError,
        create_thumbnails,
        pipeline_execution_lock,
        select_pending_videos,
        write_json_atomic,
    )
except ModuleNotFoundError:  # Direct ``python API/process_video_api_gpu.py``.
    from gpu_staged_worker import JobOutcome, StagedGpuWorker
    from local_ai_api import (
        JobCreate,
        JobStore,
        LocalApiSettings,
        normalize_video_url,
        safe_video_filename,
    )
    from api_common import (
        API_PASSWORD,
        API_USERNAME,
        DEFAULT_BASE_URL,
        AiApiClient,
        ApiError,
        ConsoleProgress,
        PendingVideo,
        PipelineBusyError,
        create_thumbnails,
        pipeline_execution_lock,
        select_pending_videos,
        write_json_atomic,
    )


DEFAULT_CONFIG = PIPELINE_ROOT / "configs" / "default.yaml"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "runs" / "api_pipeline_gpu"
# One stable lease path prevents multiple API worker processes from sharing the
# same GPU at once.
DEFAULT_PIPELINE_LOCK = PROJECT_ROOT / "runs" / "api_pipeline" / ".pipeline.lock"


@dataclass(frozen=True, slots=True)
class PreparedVideo:
    pending: PendingVideo
    local_video: Path
    media_root: Path


@dataclass(frozen=True, slots=True)
class InferenceArtifact:
    prepared: PreparedVideo
    run_result: Any
    run_directory: Path
    events: list[dict[str, Any]]


class PublishOutcomeUnknown(RuntimeError):
    """The submit request may have reached the server before transport failed."""


def _as_pending(item: Any) -> PendingVideo:
    if isinstance(item, PendingVideo):
        return item
    return PendingVideo(
        media_recordid=int(item.media_recordid),
        file_name=str(item.file_name),
        video_url=str(item.video_url),
        cameraid=int(item.cameraid) if item.cameraid is not None else None,
    )


class ApiPrepareStage:
    """Lane-local authenticated downloader and status owner."""

    def __init__(
        self,
        *,
        base_url: str,
        output_root: Path,
        timeout_seconds: float,
    ) -> None:
        self.output_root = Path(output_root)
        self.client = AiApiClient(
            base_url,
            username=API_USERNAME,
            password=API_PASSWORD,
            timeout_seconds=timeout_seconds,
        )

    def __enter__(self) -> "ApiPrepareStage":
        self.client.login()
        self.client.refresh_access_token()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.client.close()

    def prepare(self, item: Any) -> PreparedVideo:
        pending = _as_pending(item)
        media_root = self.output_root / f"media_{pending.media_recordid}"
        local_video = media_root / "downloads" / pending.file_name
        print(f"\n[{pending.media_recordid}] Marking video as processing")
        self.client.update_ai_status(pending.media_recordid, 1)
        print(f"[{pending.media_recordid}] Downloading/prefetching {pending.video_url}")
        self.client.download_video(pending, local_video)
        return PreparedVideo(
            pending=pending,
            local_video=local_video,
            media_root=media_root,
        )

    def mark_failed(
        self,
        item: Any,
        error: BaseException,
        *,
        stage: str,
    ) -> None:
        pending = _as_pending(item)
        print(
            f"[{pending.media_recordid}] {stage} failed: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        self.client.update_ai_status(pending.media_recordid, 3)


class ApiPublishStage:
    """Lane-local thumbnail uploader and final result submitter."""

    def __init__(self, *, base_url: str, timeout_seconds: float) -> None:
        self.client = AiApiClient(
            base_url,
            username=API_USERNAME,
            password=API_PASSWORD,
            timeout_seconds=timeout_seconds,
        )

    def __enter__(self) -> "ApiPublishStage":
        self.client.login()
        self.client.refresh_access_token()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.client.close()

    def publish(self, artifact: InferenceArtifact) -> Mapping[str, Any]:
        pending = artifact.prepared.pending
        thumbnails = create_thumbnails(
            artifact.prepared.local_video,
            artifact.run_result,
            artifact.run_directory / "api_thumbnails",
        )
        events_by_id = {int(event["object_id"]): event for event in artifact.events}
        for object_id, event in sorted(events_by_id.items()):
            print(f"[{pending.media_recordid}] Uploading thumbnail for object {object_id}")
            event["thumbnail"] = self.client.upload_image(
                pending.media_recordid,
                thumbnails[object_id],
            )

        write_json_atomic(
            artifact.run_directory / "ai_result_submitted.json",
            artifact.events,
        )
        print(
            f"[{pending.media_recordid}] Submitting {len(artifact.events)} objects "
            f"({artifact.run_result.summary.accepted} accepted plates)"
        )
        try:
            response = self.client.submit_results(
                pending.media_recordid,
                artifact.events,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise PublishOutcomeUnknown(
                "submit transport failed after the request may have been sent; "
                "remote ai_status was left unchanged for reconciliation"
            ) from exc
        write_json_atomic(
            artifact.run_directory / "api_submit_response.json",
            response,
        )
        response_data = response.get("data")
        response_status = (
            response_data.get("ai_status")
            if isinstance(response_data, Mapping)
            else None
        )
        if response_status != 2:
            self.client.update_ai_status(pending.media_recordid, 2)
        print(f"[{pending.media_recordid}] Completed: {artifact.run_directory}")
        return response

    def mark_failed(
        self,
        item: Any,
        error: BaseException,
        *,
        stage: str,
    ) -> None:
        pending = _as_pending(item)
        print(
            f"[{pending.media_recordid}] {stage} failed: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        if isinstance(error, PublishOutcomeUnknown):
            return
        self.client.update_ai_status(pending.media_recordid, 3)


def create_pipeline_factory(*, config_path: Path, device: str) -> Any:
    """Return a factory that loads one bundle and injects it permanently."""

    def factory() -> Any:
        config = load_config(config_path).with_device(str(device))
        config.validate_files(
            require_models=True,
            require_tracker=True,
            require_characters=True,
        )
        validate_configured_engines(config)
        print(f"Loading persistent pipeline models on device {device}")
        bundle = YoloModelBundle.load(config, load_characters=True)
        return VideoPlatePipeline(config, model_bundle=bundle)

    return factory


def run_inference(
    pipeline: Any,
    prepared: PreparedVideo,
    *,
    save_crops: bool,
    save_video: bool,
) -> InferenceArtifact:
    """Run one video using the already-loaded pipeline instance."""

    pending = prepared.pending
    print(f"[{pending.media_recordid}] Running pipeline on {prepared.local_video}")
    result = pipeline.run(
        prepared.local_video,
        prepared.media_root / "runs",
        progress=ConsoleProgress(),
        save_crops=save_crops,
        save_video=save_video,
    )
    run_directory = pipeline.last_run_directory
    if run_directory is None:
        raise RuntimeError("Pipeline completed without publishing a run directory")
    events = [dict(event) for event in result.to_output_payload()]
    # This manifest makes inference output recoverable before network publishing
    # begins and is intentionally separate from the public results.json schema.
    write_json_atomic(run_directory / "ai_result_pending.json", events)
    return InferenceArtifact(
        prepared=prepared,
        run_result=result,
        run_directory=run_directory,
        events=events,
    )


def create_worker(
    *,
    base_url: str,
    config_path: Path,
    output_root: Path,
    device: str,
    timeout_seconds: float,
    save_crops: bool,
    save_video: bool,
) -> StagedGpuWorker[Any, PreparedVideo, InferenceArtifact, Any]:
    """Build the production worker with queue capacities fixed by the design."""

    return StagedGpuWorker(
        prepare_stage_factory=lambda: ApiPrepareStage(
            base_url=base_url,
            output_root=output_root,
            timeout_seconds=timeout_seconds,
        ),
        pipeline_factory=create_pipeline_factory(
            config_path=config_path,
            device=device,
        ),
        infer=lambda pipeline, prepared: run_inference(
            pipeline,
            prepared,
            save_crops=save_crops,
            save_video=save_video,
        ),
        publish_stage_factory=lambda: ApiPublishStage(
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        ),
        input_queue_size=1,
        ready_queue_size=1,
        publish_queue_size=2,
        item_key=lambda item: str(
            getattr(item, "job_id", None)
            or getattr(item, "media_recordid", item)
        ),
    )


def _print_outcome(outcome: JobOutcome[Any]) -> bool:
    pending = _as_pending(outcome.item)
    if outcome.success:
        print(f"[{pending.media_recordid}] Publish confirmed")
        return True
    print(
        f"[{pending.media_recordid}] Failed in {outcome.stage}: "
        f"{type(outcome.error).__name__}: {outcome.error}",
        file=sys.stderr,
    )
    if outcome.status_error is not None:
        print(
            f"[{pending.media_recordid}] Could not set ai_status=3: "
            f"{outcome.status_error}",
            file=sys.stderr,
        )
    return False


def _discovery_client(args: argparse.Namespace) -> AiApiClient:
    client = AiApiClient(
        args.base_url,
        username=API_USERNAME,
        password=API_PASSWORD,
        timeout_seconds=args.timeout,
    )
    client.login()
    client.refresh_access_token()
    return client


def _list_selected(
    client: AiApiClient,
    args: argparse.Namespace,
    *,
    maximum: int,
) -> list[PendingVideo]:
    if args.media_record_id is None:
        pending, _ = client.list_pending(
            cameraid=args.camera_id,
            limit=args.limit,
            page=args.page,
            start_time=args.start_time,
            end_time=args.end_time,
        )
        return select_pending_videos(
            pending,
            media_recordid=None,
            max_videos=maximum,
        )

    # The pending-list endpoint does not support filtering by media_recordid.
    # Search it page by page so callers do not have to guess a page whose
    # contents can shift whenever new pending videos arrive. A larger internal
    # page only reduces HTTP round trips; exactly one matching video is returned.
    target_id = int(args.media_record_id)
    lookup_limit = max(int(args.limit), 1000)
    page = 1
    total_pages: int | None = None
    while total_pages is None or page <= total_pages:
        pending, payload = client.list_pending(
            cameraid=args.camera_id,
            limit=lookup_limit,
            page=page,
            start_time=args.start_time,
            end_time=args.end_time,
        )
        selected = [video for video in pending if video.media_recordid == target_id]
        if selected:
            print(f"Found media_recordid={target_id} on pending page {page}")
            return selected

        raw_total = payload.get("matched_records")
        try:
            matched_records = int(raw_total)
        except (TypeError, ValueError):
            matched_records = None
        if matched_records is not None and matched_records >= 0:
            total_pages = max(1, (matched_records + lookup_limit - 1) // lookup_limit)
        elif len(pending) < lookup_limit:
            break
        if not pending:
            break
        page += 1

    scope = "the pending list"
    if args.camera_id is not None or args.start_time or args.end_time:
        scope = "the filtered pending list"
    raise ApiError(f"media_recordid={target_id} is not present in {scope}")


def run_pull_worker(
    args: argparse.Namespace,
    *,
    config_path: Path,
    output_root: Path,
) -> int:
    """Run one pending-page batch or continuously poll with ``--watch``."""

    worker = create_worker(
        base_url=str(args.base_url),
        config_path=config_path,
        output_root=output_root,
        device=str(args.device),
        timeout_seconds=float(args.timeout),
        save_crops=bool(args.save_crops),
        save_video=bool(args.save_video),
    )
    failures = 0
    submitted = 0
    completed = 0
    seen: set[int] = set()
    interrupted = False

    # The lock includes model loading, idle watch time, and bundle destruction.
    with pipeline_execution_lock(DEFAULT_PIPELINE_LOCK, wait=bool(args.watch)):
        worker.start()
        try:
            with _discovery_client(args) as client:
                if not args.watch:
                    maximum = args.max_videos if args.max_videos is not None else 1
                    selected = _list_selected(client, args, maximum=maximum)
                    if not selected:
                        print("No pending videos matched the request")
                    for pending in selected:
                        worker.submit(pending)
                        submitted += 1
                    worker.close_submissions()
                else:
                    print(f"Watching pending videos every {args.poll_interval:g}s")
                    while args.max_videos is None or submitted < args.max_videos:
                        maximum = args.limit
                        if args.max_videos is not None:
                            maximum = min(maximum, args.max_videos - submitted)
                        selected = _list_selected(client, args, maximum=max(1, maximum))
                        new_items = [
                            item for item in selected
                            if item.media_recordid not in seen
                        ]
                        for pending in new_items:
                            seen.add(pending.media_recordid)
                            worker.submit(pending)
                            submitted += 1
                            if args.max_videos is not None and submitted >= args.max_videos:
                                break

                        while True:
                            try:
                                outcome = worker.get_outcome_nowait()
                            except queue.Empty:
                                break
                            completed += 1
                            failures += not _print_outcome(outcome)
                        if args.max_videos is not None and submitted >= args.max_videos:
                            break
                        time.sleep(float(args.poll_interval))
                    worker.close_submissions()
        except KeyboardInterrupt:
            interrupted = True
            print("Interrupted; draining already submitted videos", file=sys.stderr)
            worker.close_submissions()
        finally:
            worker.close_submissions()
            worker.join()

        while completed < submitted:
            outcome = worker.get_outcome()
            completed += 1
            failures += not _print_outcome(outcome)
    if interrupted:
        return 130
    return 1 if failures else 0


class StagedJobService:
    """Bridge the existing additive SQLite contract to the staged coordinator."""

    def __init__(self, store: JobStore, worker: StagedGpuWorker[Any, Any, Any, Any]) -> None:
        self.store = store
        self.worker = worker
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive()) and self.worker.is_alive

    def start(self) -> None:
        self.worker.start()
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="gpu-staged-sqlite-bridge",
            daemon=True,
        )
        self._thread.start()

    def wake(self) -> None:
        self._wake_event.set()

    def stop(self, timeout: float | None = None) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def snapshot(self) -> dict[str, Any]:
        state = self.worker.snapshot()
        state["worker_alive"] = self.is_alive
        return state

    def _record_outcome(self, outcome: JobOutcome[Any]) -> None:
        job_id = str(outcome.item.job_id)
        if outcome.success:
            self.store.mark_succeeded(job_id, outcome.result)
            return
        error = outcome.error or RuntimeError("Unknown staged worker failure")
        message = f"{outcome.stage}: {type(error).__name__}: {error}"
        if outcome.status_error is not None:
            message += f"; status update failed: {outcome.status_error}"
        self.store.mark_failed(job_id, message)

    def _drain_outcomes(self) -> int:
        drained = 0
        while True:
            try:
                outcome = self.worker.get_outcome_nowait()
            except queue.Empty:
                return drained
            self._record_outcome(outcome)
            drained += 1

    def _run(self) -> None:
        try:
            while not self._stop_event.is_set():
                self._drain_outcomes()
                job = self.store.peek_next_queued()
                if job is None:
                    self._wake_event.wait(timeout=0.2)
                    self._wake_event.clear()
                    continue
                claimed = self.store.claim(job.job_id)
                if claimed is not None:
                    try:
                        self.worker.submit(claimed)
                    except BaseException as exc:
                        self.store.mark_failed(
                            claimed.job_id,
                            f"scheduler: {type(exc).__name__}: {exc}",
                        )
                        raise
            self.worker.close_submissions()
            self.worker.join()
            self._drain_outcomes()
        except BaseException as exc:
            print(f"Staged SQLite bridge stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
            self.worker.close_submissions()


def create_staged_app(
    *,
    settings: LocalApiSettings,
    worker: StagedGpuWorker[Any, Any, Any, Any],
    lock_path: Path = DEFAULT_PIPELINE_LOCK,
) -> Any:
    """Create the independent LAN API without using the legacy JobWorker."""

    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.responses import JSONResponse
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Missing API dependencies. Install API/requirements_api.txt"
        ) from exc

    store = JobStore(settings.database_path)
    service = StagedJobService(store, worker)

    @asynccontextmanager
    async def lifespan(app: Any):
        interrupted = store.initialize()
        if interrupted:
            print(f"Marked {interrupted} interrupted API job(s) as failed")
        with pipeline_execution_lock(lock_path, wait=True):
            service.start()
            try:
                yield
            finally:
                service.stop()

    app = FastAPI(
        title="Local AI GPU Staged Video Processing API",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.state.job_store = store
    app.state.staged_worker = service

    @app.get("/health")
    def health() -> dict[str, Any]:
        counts = store.status_counts()
        staged = service.snapshot()
        active_jobs = staged["active_jobs"]
        active_job_id = (
            active_jobs.get("inference")
            or active_jobs.get("prepare")
            or active_jobs.get("publish")
        )
        return {
            "status": "ok" if staged["worker_alive"] else "degraded",
            "worker_alive": staged["worker_alive"],
            "active_job_id": active_job_id,
            "active_jobs": active_jobs,
            "gpu_state": staged["gpu_state"],
            "queue_depths": staged["queue_depths"],
            "queued_jobs": counts["queued"],
            "jobs": counts,
        }

    @app.post("/v1/jobs")
    def create_job(request: JobCreate) -> Any:
        try:
            video_url = normalize_video_url(request.url, base_url=settings.base_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        file_name = safe_video_filename(
            request.file_name or video_url,
            fallback=f"media_{request.media_recordid}.mp4",
        )
        job, created = store.enqueue(
            media_recordid=request.media_recordid,
            file_name=file_name,
            video_url=video_url,
            cameraid=request.cameraid,
        )
        service.wake()
        payload = job.to_payload()
        payload["created"] = created
        payload["status_url"] = f"/v1/jobs/{job.job_id}"
        return JSONResponse(status_code=202 if created else 200, content=payload)

    @app.get("/v1/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return job.to_payload()

    return app


def serve_api(
    args: argparse.Namespace,
    *,
    config_path: Path,
    output_root: Path,
) -> int:
    worker = create_worker(
        base_url=str(args.base_url),
        config_path=config_path,
        output_root=output_root,
        device=str(args.device),
        timeout_seconds=float(args.timeout),
        save_crops=bool(args.save_crops),
        save_video=bool(args.save_video),
    )
    settings = LocalApiSettings(
        base_url=str(args.base_url),
        database_path=(args.job_db or output_root / "jobs.sqlite3").resolve(),
    )
    app = create_staged_app(settings=settings, worker=worker)
    import uvicorn

    print(f"Serving staged local AI API at http://{args.host}:{args.port}")
    uvicorn.run(app, host=str(args.host), port=int(args.port), workers=1, log_level="info")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Keep pipeline resident while overlapping video "
            "download, inference, and API publishing."
        )
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AI_API_BASE_URL", DEFAULT_BASE_URL),
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--device", default=os.environ.get("AI_DEVICE", "0"))
    parser.add_argument("--camera-id", type=int)
    parser.add_argument("--media-record-id", type=int)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument(
        "--page",
        type=int,
        default=1,
        help="Pending page for batch mode; ignored with --media-record-id.",
    )
    parser.add_argument("--start-time")
    parser.add_argument("--end-time")
    parser.add_argument(
        "--max-videos",
        type=int,
        default=None,
        help="One-shot defaults to 1; --watch defaults to unlimited.",
    )
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--job-db", type=Path)
    parser.add_argument(
        "--save-crops",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Save debug crops (default: False).",
    )
    parser.add_argument("--save-video", action="store_true", default=False)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def validate_args(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.limit < 1:
        parser.error("--limit must be >= 1")
    if args.page < 1:
        parser.error("--page must be >= 1")
    if args.max_videos is not None and args.max_videos < 1:
        parser.error("--max-videos must be >= 1")
    if args.poll_interval <= 0:
        parser.error("--poll-interval must be > 0")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.watch and args.serve:
        parser.error("--watch and --serve are mutually exclusive")
    if args.watch and args.media_record_id is not None:
        parser.error("--watch cannot be combined with --media-record-id")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    validate_args(args, parser)

    config_path = args.config.expanduser().resolve()
    output_root = args.output.expanduser().resolve()
    config = load_config(config_path).with_device(str(args.device))
    config.validate_files(
        require_models=True,
        require_tracker=True,
        require_characters=True,
    )
    validate_configured_engines(config)
    if args.dry_run:
        print(f"GPU pipeline validation passed: {config_path}")
        return 0

    output_root.mkdir(parents=True, exist_ok=True)
    try:
        if args.serve:
            return serve_api(args, config_path=config_path, output_root=output_root)
        return run_pull_worker(args, config_path=config_path, output_root=output_root)
    except PipelineBusyError as exc:
        print(f"GPU pipeline is busy: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ApiPrepareStage",
    "ApiPublishStage",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_PIPELINE_LOCK",
    "PIPELINE_ROOT",
    "InferenceArtifact",
    "PreparedVideo",
    "PublishOutcomeUnknown",
    "StagedJobService",
    "build_parser",
    "create_pipeline_factory",
    "create_staged_app",
    "create_worker",
    "main",
    "run_inference",
    "validate_configured_engines",
]
