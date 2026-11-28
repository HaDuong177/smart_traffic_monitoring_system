from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient

from API.local_ai_api import (
    JobStore,
    JobWorker,
    LocalApiSettings,
    create_app,
    normalize_video_url,
)


def wait_until(predicate, *, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition was not met before timeout")


def enqueue(store: JobStore, media_recordid: int):
    return store.enqueue(
        media_recordid=media_recordid,
        file_name=f"{media_recordid}.mp4",
        video_url=f"http://example.test/videos/{media_recordid}.mp4",
        cameraid=1769,
    )


def test_normalize_video_url_accepts_server_relative_path() -> None:
    assert normalize_video_url(
        "/uploads/video.mp4", base_url="http://example.test"
    ) == "http://example.test/uploads/video.mp4"


def test_store_is_idempotent_and_retries_only_failed_jobs(tmp_path: Path) -> None:
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.initialize()

    first, created = enqueue(store, 27922)
    duplicate, duplicate_created = enqueue(store, 27922)
    assert created is True
    assert duplicate_created is False
    assert duplicate.job_id == first.job_id

    store.mark_failed(first.job_id, "test failure")
    retry, retry_created = enqueue(store, 27922)
    assert retry_created is True
    assert retry.job_id != first.job_id
    assert retry.attempt == 2


def test_initialize_keeps_queued_and_fails_interrupted_running_job(
    tmp_path: Path,
) -> None:
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.initialize()
    running, _ = enqueue(store, 100)
    queued, _ = enqueue(store, 101)
    assert store.claim(running.job_id) is not None

    assert store.initialize() == 1
    assert store.get(running.job_id).status == "failed"  # type: ignore[union-attr]
    assert store.get(queued.job_id).status == "queued"  # type: ignore[union-attr]


def test_http_create_duplicate_status_health_and_validation(tmp_path: Path) -> None:
    app = create_app(
        settings=LocalApiSettings(
            base_url="http://example.test",
            database_path=tmp_path / "jobs.sqlite3",
        ),
        processor=lambda job: {"success": True},
        start_worker=False,
    )

    with TestClient(app) as client:
        response = client.post(
            "/v1/jobs",
            json={
                "media_recordid": 27922,
                "url": "/uploads/example.mp4",
                "cameraid": 1769,
            },
        )
        assert response.status_code == 202
        created = response.json()
        assert created["status"] == "queued"
        assert created["url"] == "http://example.test/uploads/example.mp4"

        duplicate = client.post(
            "/v1/jobs",
            json={"media_recordid": 27922, "url": "/other/video.mp4"},
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["job_id"] == created["job_id"]
        assert duplicate.json()["created"] is False

        status = client.get(created["status_url"])
        assert status.status_code == 200
        assert status.json()["media_recordid"] == 27922

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["queued_jobs"] == 1

        invalid = client.post(
            "/v1/jobs",
            json={"media_recordid": 1, "url": "ftp://example/video.mp4"},
        )
        assert invalid.status_code == 422
        assert client.get("/v1/jobs/not-found").status_code == 404


def test_worker_processes_jobs_one_at_a_time(tmp_path: Path) -> None:
    store = JobStore(tmp_path / "jobs.sqlite3")
    store.initialize()
    first, _ = enqueue(store, 200)
    second, _ = enqueue(store, 201)

    state_lock = threading.Lock()
    active = 0
    max_active = 0
    processed: list[int] = []

    def processor(job):
        nonlocal active, max_active
        with state_lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        with state_lock:
            processed.append(job.media_recordid)
            active -= 1
        return {"success": True, "media_recordid": job.media_recordid}

    worker = JobWorker(store, processor, execution_guard=nullcontext)
    worker.start()
    worker.wake()
    try:
        wait_until(
            lambda: store.get(first.job_id).status == "succeeded"  # type: ignore[union-attr]
            and store.get(second.job_id).status == "succeeded"  # type: ignore[union-attr]
        )
    finally:
        worker.stop()

    assert processed == [200, 201]
    assert max_active == 1
