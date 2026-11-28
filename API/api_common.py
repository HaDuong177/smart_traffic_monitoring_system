"""Shared HTTP client, schemas, thumbnails, and GPU lock for the API worker."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urljoin

import cv2
import numpy as np
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = os.environ.get("AI_API_BASE_URL", "http://127.0.0.1")
API_USERNAME = os.environ.get("AI_API_USERNAME", "")
API_PASSWORD = os.environ.get("AI_API_PASSWORD", "")
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "runs" / "api_pipeline"
DEFAULT_PIPELINE_LOCK = DEFAULT_OUTPUT_ROOT / ".pipeline.lock"

CLASS_BGR_COLORS: dict[str, tuple[int, int, int]] = {
    "car": (70, 220, 70),
    "motorcycle": (20, 180, 255),
    "bus": (190, 80, 255),
    "truck": (255, 100, 100),
}


class ApiError(RuntimeError):
    """Raised when the server returns an HTTP or application-level failure."""


class PipelineBusyError(RuntimeError):
    """Raised when another process is already using the video pipeline."""


def _try_lock_file(stream: Any) -> bool:
    """Try to take a one-byte advisory lock without blocking."""

    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    import fcntl

    try:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock_file(stream: Any) -> None:
    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return

    import fcntl

    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


@contextmanager
def pipeline_execution_lock(
    path: Path = DEFAULT_PIPELINE_LOCK,
    *,
    wait: bool,
    poll_seconds: float = 0.5,
) -> Iterable[None]:
    """Ensure only one CLI/API process can use the GPU pipeline at a time."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()

        while not _try_lock_file(stream):
            if not wait:
                raise PipelineBusyError(
                    "The plate pipeline is busy in another CLI/API process"
                )
            time.sleep(poll_seconds)
        try:
            yield
        finally:
            _unlock_file(stream)


def parse_json_response(text: str) -> Any:
    """Decode JSON even when a PHP warning appears before the JSON payload."""

    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character not in "[{":
            continue
        try:
            payload, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        return payload
    preview = text.strip().replace("\n", " ")[:300]
    raise ApiError(f"Server response does not contain valid JSON: {preview!r}")


def write_json_atomic(path: Path, payload: Any) -> None:
    """Write a UTF-8 JSON file without exposing a partial final file."""

    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.partial")
    try:
        with partial.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def safe_filename(value: str, *, fallback: str) -> str:
    """Return a portable basename for one downloaded video."""

    name = Path(value.split("?", 1)[0]).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or fallback


@dataclass(frozen=True, slots=True)
class PendingVideo:
    media_recordid: int
    file_name: str
    video_url: str
    cameraid: int | None

    @classmethod
    def from_api(cls, record: Mapping[str, Any], *, url_host: str) -> "PendingVideo":
        try:
            media_recordid = int(record["media_recordid"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(f"Pending record has invalid media_recordid: {record!r}") from exc
        raw_url = str(record.get("url") or "").strip()
        if not raw_url:
            raise ApiError(f"Pending record {media_recordid} has no video URL")
        full_url = urljoin(url_host.rstrip("/") + "/", raw_url)
        file_name = safe_filename(
            str(record.get("file_name") or raw_url),
            fallback=f"media_{media_recordid}.mp4",
        )
        raw_cameraid = record.get("cameraid")
        try:
            cameraid = int(raw_cameraid) if raw_cameraid is not None else None
        except (TypeError, ValueError):
            cameraid = None
        return cls(
            media_recordid=media_recordid,
            file_name=file_name,
            video_url=full_url,
            cameraid=cameraid,
        )


class AiApiClient:
    """Authenticated client for the six endpoints in HUONG_DAN_API_AI.md."""

    def __init__(
        self,
        base_url: str,
        *,
        username: str,
        password: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout_seconds = float(timeout_seconds)
        self.session = requests.Session()
        self.access_token = ""
        self.refresh_token = ""
        self.access_expires_at = 0.0

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "AiApiClient":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def _url(self, endpoint: str) -> str:
        return f"{self.base_url}/json/api/{endpoint.lstrip('/')}"

    def _decode_response(self, response: requests.Response) -> Any:
        try:
            payload = parse_json_response(response.text)
        except ApiError:
            response.raise_for_status()
            raise
        if not response.ok:
            raise ApiError(
                f"HTTP {response.status_code} from {response.url}: {payload!r}"
            )
        if isinstance(payload, Mapping) and payload.get("success") is False:
            message = payload.get("message") or payload.get("error") or payload
            raise ApiError(f"API rejected {response.url}: {message}")
        return payload

    def _set_access_token(self, payload: Mapping[str, Any]) -> str:
        token = str(payload.get("access_token") or "").strip()
        if not token:
            raise ApiError(f"Token response has no access_token: {payload!r}")
        try:
            expires_in = max(1.0, float(payload.get("expires_in", 3600)))
        except (TypeError, ValueError):
            expires_in = 3600.0
        self.access_token = token
        self.access_expires_at = time.monotonic() + expires_in
        return token

    def login(self) -> Mapping[str, Any]:
        response = self.session.post(
            self._url("login.php"),
            json={"membername": self.username, "memberpass": self.password},
            timeout=self.timeout_seconds,
        )
        payload = self._decode_response(response)
        if not isinstance(payload, Mapping):
            raise ApiError(f"Unexpected login response: {payload!r}")
        self._set_access_token(payload)
        self.refresh_token = str(payload.get("refresh_token") or "").strip()
        if not self.refresh_token:
            raise ApiError("Login response has no refresh_token")
        return payload

    def refresh_access_token(self) -> Mapping[str, Any]:
        """Call getTokenFromRefreshToken.php and replace the current token."""

        if not self.refresh_token:
            raise ApiError("Cannot refresh before login")
        response = self.session.post(
            self._url("getTokenFromRefreshToken.php"),
            json={"refresh_token": self.refresh_token},
            timeout=self.timeout_seconds,
        )
        payload = self._decode_response(response)
        if not isinstance(payload, Mapping):
            raise ApiError(f"Unexpected refresh response: {payload!r}")
        self._set_access_token(payload)
        refreshed_refresh = str(payload.get("refresh_token") or "").strip()
        if refreshed_refresh:
            self.refresh_token = refreshed_refresh
        return payload

    def _ensure_access_token(self) -> None:
        if not self.access_token:
            raise ApiError("Client is not logged in")
        if time.monotonic() >= self.access_expires_at - 60.0:
            self.refresh_access_token()

    def _authenticated_request(
        self,
        method: str,
        endpoint: str,
        **kwargs: Any,
    ) -> requests.Response:
        self._ensure_access_token()
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["Authorization"] = f"Bearer {self.access_token}"
        response = self.session.request(
            method,
            self._url(endpoint),
            headers=headers,
            timeout=kwargs.pop("timeout", self.timeout_seconds),
            **kwargs,
        )
        if response.status_code != 401:
            return response
        response.close()
        self.refresh_access_token()
        headers["Authorization"] = f"Bearer {self.access_token}"
        return self.session.request(
            method,
            self._url(endpoint),
            headers=headers,
            timeout=kwargs.pop("timeout", self.timeout_seconds),
            **kwargs,
        )

    def list_pending(
        self,
        *,
        cameraid: int | None,
        limit: int,
        page: int,
        start_time: str | None,
        end_time: str | None,
    ) -> tuple[list[PendingVideo], Mapping[str, Any]]:
        params: dict[str, Any] = {"limit": limit, "page": page}
        if cameraid is not None:
            params["cameraid"] = cameraid
        if start_time:
            params["start_time"] = start_time
        if end_time:
            params["end_time"] = end_time
        response = self._authenticated_request(
            "GET", "list_video_ai_pending.php", params=params
        )
        payload = self._decode_response(response)
        if not isinstance(payload, Mapping):
            raise ApiError(f"Unexpected pending-list response: {payload!r}")
        records = payload.get("data")
        if not isinstance(records, list):
            raise ApiError("Pending-list response has no data array")
        url_host = str(payload.get("url_host") or self.base_url)
        return (
            [PendingVideo.from_api(record, url_host=url_host) for record in records],
            payload,
        )

    def update_ai_status(self, media_recordid: int, ai_status: int) -> Mapping[str, Any]:
        if ai_status not in {0, 1, 2, 3}:
            raise ValueError("ai_status must be 0, 1, 2, or 3")
        response = self._authenticated_request(
            "POST",
            "update_ai_status.php",
            json={"media_recordid": int(media_recordid), "ai_status": ai_status},
        )
        payload = self._decode_response(response)
        if not isinstance(payload, Mapping):
            raise ApiError(f"Unexpected status response: {payload!r}")
        return payload

    def upload_image(self, media_recordid: int, image_path: Path) -> str:
        """Upload one thumbnail, refreshing and reopening the file after 401."""

        image_path = Path(image_path)
        if not image_path.is_file():
            raise FileNotFoundError(f"Thumbnail does not exist: {image_path}")
        for attempt in range(2):
            self._ensure_access_token()
            headers = {"Authorization": f"Bearer {self.access_token}"}
            with image_path.open("rb") as stream:
                response = self.session.post(
                    self._url("upload_ai_image.php"),
                    params={"media_recordid": int(media_recordid)},
                    headers=headers,
                    files={"image": (image_path.name, stream, "image/jpeg")},
                    timeout=max(self.timeout_seconds, 120.0),
                )
            if response.status_code == 401 and attempt == 0:
                response.close()
                self.refresh_access_token()
                continue
            payload = self._decode_response(response)
            if not isinstance(payload, Mapping):
                raise ApiError(f"Unexpected upload response: {payload!r}")
            data = payload.get("data")
            image_url = str(data.get("image_url") if isinstance(data, Mapping) else "")
            if not image_url:
                raise ApiError(f"Upload response has no data.image_url: {payload!r}")
            return image_url
        raise ApiError(f"Could not upload thumbnail: {image_path}")

    def submit_results(
        self,
        media_recordid: int,
        events: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any]:
        response = self._authenticated_request(
            "POST",
            "submit_ai_result.php",
            params={"media_recordid": int(media_recordid)},
            json=list(events),
            timeout=max(self.timeout_seconds, 120.0),
        )
        payload = self._decode_response(response)
        if not isinstance(payload, Mapping):
            raise ApiError(f"Unexpected submit response: {payload!r}")
        return payload

    def download_video(self, video: PendingVideo, destination: Path) -> Path:
        """Return a cached video or download it transactionally."""

        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file() and destination.stat().st_size > 0:
            print(f"Reusing cached video: {destination}")
            return destination

        partial = destination.with_name(f"{destination.name}.partial")
        partial.unlink(missing_ok=True)
        try:
            for attempt in range(2):
                self._ensure_access_token()
                headers = {"Authorization": f"Bearer {self.access_token}"}
                response = self.session.get(
                    video.video_url,
                    headers=headers,
                    stream=True,
                    timeout=(self.timeout_seconds, max(self.timeout_seconds, 300.0)),
                )
                if response.status_code == 401 and attempt == 0:
                    response.close()
                    self.refresh_access_token()
                    continue
                if not response.ok:
                    raise ApiError(
                        f"HTTP {response.status_code} while downloading {video.video_url}"
                    )
                with partial.open("wb") as stream:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            stream.write(chunk)
                response.close()
                break
            if not partial.is_file() or partial.stat().st_size == 0:
                raise ApiError(f"Downloaded video is empty: {video.video_url}")
            os.replace(partial, destination)
            return destination
        finally:
            partial.unlink(missing_ok=True)


class ConsoleProgress:
    def __init__(self) -> None:
        self.last_processed = 0
        self.last_report_time = 0.0

    def __call__(self, processed: int, total: int, elapsed: float) -> None:
        now = time.monotonic()
        finished = total > 0 and processed >= total
        if not finished and processed != 1 and processed - self.last_processed < 25:
            if now - self.last_report_time < 10.0:
                return
        total_text = str(total) if total > 0 else "?"
        rate = processed / elapsed if elapsed > 0 else 0.0
        print(f"Frames {processed}/{total_text} | {elapsed:.1f}s | {rate:.2f} FPS")
        self.last_processed = processed
        self.last_report_time = now


def choose_representative_detection(plate: Any) -> Any | None:
    detections = list(getattr(plate, "detections", ()) or ())
    if not detections:
        return None
    preferred_frames = [
        int(appearance.best_frame)
        for appearance in getattr(plate, "appearances", ())
        if int(getattr(appearance, "best_frame", -1)) >= 0
    ]
    if preferred_frames:
        return min(
            detections,
            key=lambda detection: (
                min(
                    abs(int(detection.frame_index) - frame)
                    for frame in preferred_frames
                ),
                -float(detection.confidence),
                int(detection.frame_index),
            ),
        )
    return min(
        detections,
        key=lambda detection: (
            -float(detection.confidence),
            -float(detection.bbox.area),
            int(detection.frame_index),
        ),
    )


def _fallback_thumbnail(plate: Any) -> np.ndarray:
    image = np.zeros((180, 320, 3), dtype=np.uint8)
    class_name = str(getattr(plate, "vehicle_class", "vehicle"))
    text = str(getattr(plate, "text", "") or "unknown")
    cv2.putText(
        image,
        f"{class_name} #{int(plate.id)}",
        (12, 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        image,
        text,
        (12, 115),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        CLASS_BGR_COLORS.get(class_name, (70, 220, 70)),
        2,
        cv2.LINE_AA,
    )
    return image


def create_thumbnails(video_path: Path, run_result: Any, output_dir: Path) -> dict[int, Path]:
    """Crop one representative tracked vehicle and draw the documented color."""

    output_dir.mkdir(parents=True, exist_ok=True)
    selected = {
        int(plate.id): (plate, choose_representative_detection(plate))
        for plate in run_result.plates
    }
    frame_targets: dict[int, list[tuple[Any, Any]]] = {}
    for plate, detection in selected.values():
        if detection is not None:
            frame_targets.setdefault(int(detection.frame_index), []).append(
                (plate, detection)
            )

    images: dict[int, np.ndarray] = {}
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Cannot reopen video for thumbnails: {video_path}")
    try:
        for frame_index, targets in sorted(frame_targets.items()):
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            height, width = frame.shape[:2]
            for plate, detection in targets:
                x1, y1, x2, y2 = detection.bbox.to_xyxy()
                box_width = max(1.0, x2 - x1)
                box_height = max(1.0, y2 - y1)
                pad_x = int(round(box_width * 0.10))
                pad_y = int(round(box_height * 0.10))
                crop_x1 = max(0, int(math.floor(x1)) - pad_x)
                crop_y1 = max(0, int(math.floor(y1)) - pad_y)
                crop_x2 = min(width, int(math.ceil(x2)) + pad_x)
                crop_y2 = min(height, int(math.ceil(y2)) + pad_y)
                crop = frame[crop_y1:crop_y2, crop_x1:crop_x2].copy()
                if crop.size == 0:
                    continue
                class_name = str(plate.vehicle_class)
                color = CLASS_BGR_COLORS.get(class_name, (70, 220, 70))
                local_x1 = max(0, int(round(x1)) - crop_x1)
                local_y1 = max(0, int(round(y1)) - crop_y1)
                local_x2 = min(crop.shape[1] - 1, int(round(x2)) - crop_x1)
                local_y2 = min(crop.shape[0] - 1, int(round(y2)) - crop_y1)
                cv2.rectangle(
                    crop,
                    (local_x1, local_y1),
                    (local_x2, local_y2),
                    color,
                    2,
                )
                note = plate.text if plate.status == "accepted" else "unknown"
                label = f"{class_name} #{int(plate.id)} | {note}"
                cv2.putText(
                    crop,
                    label,
                    (4, min(max(18, local_y1 + 18), crop.shape[0] - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    color,
                    2,
                    cv2.LINE_AA,
                )
                images[int(plate.id)] = crop
    finally:
        capture.release()

    paths: dict[int, Path] = {}
    for plate in run_result.plates:
        object_id = int(plate.id)
        image = images.get(object_id, _fallback_thumbnail(plate))
        path = output_dir / f"object_{object_id}.jpg"
        if not cv2.imwrite(str(path), image):
            raise RuntimeError(f"Cannot write thumbnail: {path}")
        paths[object_id] = path
    return paths


def select_pending_videos(
    videos: Sequence[PendingVideo],
    *,
    media_recordid: int | None,
    max_videos: int,
) -> list[PendingVideo]:
    if media_recordid is not None:
        selected = [video for video in videos if video.media_recordid == media_recordid]
        if not selected:
            raise ApiError(
                f"media_recordid={media_recordid} is not present in the requested pending page"
            )
        return selected
    return list(videos[:max_videos])


__all__ = [
    "API_PASSWORD",
    "API_USERNAME",
    "DEFAULT_BASE_URL",
    "AiApiClient",
    "ApiError",
    "ConsoleProgress",
    "PendingVideo",
    "PipelineBusyError",
    "create_thumbnails",
    "pipeline_execution_lock",
    "select_pending_videos",
    "write_json_atomic",
]
