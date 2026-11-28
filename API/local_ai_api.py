"""LAN HTTP API and persistent single-worker queue for pushed video jobs."""

from __future__ import annotations

from contextlib import AbstractContextManager, asynccontextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import threading
import traceback
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urljoin, urlparse
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


JOB_STATUSES = ("queued", "running", "succeeded", "failed")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def safe_video_filename(value: str, *, fallback: str) -> str:
    parsed = urlparse(value.split("?", 1)[0])
    name = Path(unquote(parsed.path)).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or fallback


def normalize_video_url(value: str, *, base_url: str) -> str:
    raw_url = value.strip()
    if not raw_url:
        raise ValueError("url must not be empty")
    full_url = urljoin(base_url.rstrip("/") + "/", raw_url)
    parsed = urlparse(full_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an absolute or server-relative HTTP(S) URL")
    return full_url


@dataclass(frozen=True, slots=True)
class LocalApiSettings:
    base_url: str
    database_path: Path


@dataclass(frozen=True, slots=True)
class JobRecord:
    job_id: str
    media_recordid: int
    attempt: int
    file_name: str
    video_url: str
    cameraid: int | None
    status: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    error: str | None
    result_json: str | None

    def to_payload(self) -> dict[str, Any]:
        result: Any = None
        if self.result_json:
            try:
                result = json.loads(self.result_json)
            except json.JSONDecodeError:
                result = self.result_json
        return {
            "job_id": self.job_id,
            "media_recordid": self.media_recordid,
            "attempt": self.attempt,
            "file_name": self.file_name,
            "url": self.video_url,
            "cameraid": self.cameraid,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "result": result,
        }


class JobStore:
    """Small SQLite repository with idempotent enqueue semantics."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = Path(database_path)

    def _connect(self) -> sqlite3.Connection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    @staticmethod
    def _record(row: sqlite3.Row | None) -> JobRecord | None:
        if row is None:
            return None
        return JobRecord(
            job_id=str(row["job_id"]),
            media_recordid=int(row["media_recordid"]),
            attempt=int(row["attempt"]),
            file_name=str(row["file_name"]),
            video_url=str(row["video_url"]),
            cameraid=int(row["cameraid"]) if row["cameraid"] is not None else None,
            status=str(row["status"]),
            created_at=str(row["created_at"]),
            started_at=str(row["started_at"]) if row["started_at"] else None,
            finished_at=str(row["finished_at"]) if row["finished_at"] else None,
            error=str(row["error"]) if row["error"] else None,
            result_json=str(row["result_json"]) if row["result_json"] else None,
        )

    def initialize(self) -> int:
        """Create the schema and fail jobs interrupted by a previous process."""

        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    media_recordid INTEGER NOT NULL,
                    attempt INTEGER NOT NULL,
                    file_name TEXT NOT NULL,
                    video_url TEXT NOT NULL,
                    cameraid INTEGER,
                    status TEXT NOT NULL CHECK (
                        status IN ('queued', 'running', 'succeeded', 'failed')
                    ),
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    error TEXT,
                    result_json TEXT,
                    UNIQUE (media_recordid, attempt)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_status_created "
                "ON jobs(status, created_at)"
            )
            now = utc_now()
            cursor = connection.execute(
                """
                UPDATE jobs
                SET status = 'failed', finished_at = ?,
                    error = 'Service restarted while this job was running'
                WHERE status = 'running'
                """,
                (now,),
            )
            return int(cursor.rowcount)

    def enqueue(
        self,
        *,
        media_recordid: int,
        file_name: str,
        video_url: str,
        cameraid: int | None,
    ) -> tuple[JobRecord, bool]:
        """Return an existing non-failed job, or create a new/retry attempt."""

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            latest_row = connection.execute(
                """
                SELECT * FROM jobs
                WHERE media_recordid = ?
                ORDER BY attempt DESC
                LIMIT 1
                """,
                (int(media_recordid),),
            ).fetchone()
            latest = self._record(latest_row)
            if latest is not None and latest.status != "failed":
                connection.commit()
                return latest, False

            attempt = 1 if latest is None else latest.attempt + 1
            job_id = uuid4().hex
            created_at = utc_now()
            connection.execute(
                """
                INSERT INTO jobs (
                    job_id, media_recordid, attempt, file_name, video_url,
                    cameraid, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'queued', ?)
                """,
                (
                    job_id,
                    int(media_recordid),
                    attempt,
                    file_name,
                    video_url,
                    cameraid,
                    created_at,
                ),
            )
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            connection.commit()
            record = self._record(row)
            if record is None:
                raise RuntimeError("SQLite did not return the newly created job")
            return record, True
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return self._record(row)

    def peek_next_queued(self) -> JobRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'queued'
                ORDER BY created_at, rowid
                LIMIT 1
                """
            ).fetchone()
        return self._record(row)

    def claim(self, job_id: str) -> JobRecord | None:
        now = utc_now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs
                SET status = 'running', started_at = ?, finished_at = NULL,
                    error = NULL, result_json = NULL
                WHERE job_id = ? AND status = 'queued'
                """,
                (now, job_id),
            )
            if cursor.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return self._record(row)

    def mark_succeeded(self, job_id: str, result: Any) -> None:
        serialized = json.dumps(result, ensure_ascii=False, default=str)
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE jobs
                SET status = 'succeeded', finished_at = ?, error = NULL,
                    result_json = ?
                WHERE job_id = ? AND status = 'running'
                """,
                (utc_now(), serialized, job_id),
            )

    def mark_failed(self, job_id: str, error: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE jobs
                SET status = 'failed', finished_at = ?, error = ?, result_json = NULL
                WHERE job_id = ? AND status IN ('queued', 'running')
                """,
                (utc_now(), error[:8000], job_id),
            )

    def status_counts(self) -> dict[str, int]:
        counts = {status: 0 for status in JOB_STATUSES}
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM jobs GROUP BY status"
            ).fetchall()
        for row in rows:
            counts[str(row["status"])] = int(row["total"])
        return counts


class JobCreate(BaseModel):
    media_recordid: int = Field(gt=0)
    url: str = Field(min_length=1)
    file_name: str | None = Field(default=None, max_length=255)
    cameraid: int | None = Field(default=None, gt=0)


Processor = Callable[[JobRecord], Mapping[str, Any] | Any]
ExecutionGuard = Callable[[], AbstractContextManager[Any]]


class JobWorker:
    """One background worker; the OS-level guard coordinates other processes."""

    def __init__(
        self,
        store: JobStore,
        processor: Processor,
        execution_guard: ExecutionGuard | None = None,
    ) -> None:
        self.store = store
        self.processor = processor
        self.execution_guard = execution_guard or nullcontext
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self._active_job_id: str | None = None

    @property
    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def active_job_id(self) -> str | None:
        with self._state_lock:
            return self._active_job_id

    def start(self) -> None:
        if self.is_alive:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="local-ai-job-worker",
            daemon=True,
        )
        self._thread.start()

    def wake(self) -> None:
        self._wake_event.set()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def _set_active(self, job_id: str | None) -> None:
        with self._state_lock:
            self._active_job_id = job_id

    def _run(self) -> None:
        while not self._stop_event.is_set():
            job = self.store.peek_next_queued()
            if job is None:
                self._wake_event.wait(timeout=0.5)
                self._wake_event.clear()
                continue

            try:
                with self.execution_guard():
                    if self._stop_event.is_set():
                        return
                    claimed = self.store.claim(job.job_id)
                    if claimed is None:
                        continue
                    self._set_active(claimed.job_id)
                    try:
                        result = self.processor(claimed)
                    except Exception as exc:
                        self.store.mark_failed(claimed.job_id, f"{type(exc).__name__}: {exc}")
                        traceback.print_exc()
                    else:
                        self.store.mark_succeeded(claimed.job_id, result)
                    finally:
                        self._set_active(None)
            except Exception as exc:
                claimed = self.store.claim(job.job_id)
                if claimed is not None:
                    self.store.mark_failed(
                        claimed.job_id,
                        f"Execution guard failed: {type(exc).__name__}: {exc}",
                    )
                traceback.print_exc()


def create_app(
    *,
    settings: LocalApiSettings,
    processor: Processor,
    execution_guard: ExecutionGuard | None = None,
    start_worker: bool = True,
) -> FastAPI:
    store = JobStore(settings.database_path)
    worker = JobWorker(store, processor, execution_guard)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        interrupted = store.initialize()
        if interrupted:
            print(f"Marked {interrupted} interrupted API job(s) as failed")
        if start_worker:
            worker.start()
        yield
        worker.stop()

    app = FastAPI(
        title="Local AI Video Processing API",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.job_store = store
    app.state.job_worker = worker

    @app.get("/health")
    def health() -> dict[str, Any]:
        counts = store.status_counts()
        return {
            "status": "ok",
            "worker_alive": worker.is_alive,
            "active_job_id": worker.active_job_id,
            "queued_jobs": counts["queued"],
            "jobs": counts,
        }

    @app.post("/v1/jobs")
    def create_job(request: JobCreate) -> JSONResponse:
        try:
            video_url = normalize_video_url(request.url, base_url=settings.base_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        fallback = f"media_{request.media_recordid}.mp4"
        file_name = safe_video_filename(
            request.file_name or video_url,
            fallback=fallback,
        )
        job, created = store.enqueue(
            media_recordid=request.media_recordid,
            file_name=file_name,
            video_url=video_url,
            cameraid=request.cameraid,
        )
        worker.wake()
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


def run_api_server(
    *,
    settings: LocalApiSettings,
    processor: Processor,
    execution_guard: ExecutionGuard | None,
    host: str,
    port: int,
) -> int:
    import uvicorn

    app = create_app(
        settings=settings,
        processor=processor,
        execution_guard=execution_guard,
    )
    uvicorn.run(app, host=host, port=port, workers=1, log_level="info")
    return 0
