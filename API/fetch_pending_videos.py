"""Đăng nhập và hiển thị URL các video đang chờ AI xử lý."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any
from urllib.parse import urljoin

import requests


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


BASE_URL = os.environ.get("AI_API_BASE_URL", "http://127.0.0.1")
USERNAME = os.environ.get("AI_API_USERNAME", "")
PASSWORD = os.environ.get("AI_API_PASSWORD", "")


def parse_json(text: str) -> Any:
    """Đọc JSON kể cả khi PHP chèn warning phía trước response."""

    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character not in "[{":
            continue
        try:
            payload, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        return payload
    raise RuntimeError("Server không trả về JSON hợp lệ")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Đăng nhập và in URL các video đang chờ AI xử lý."
    )
    parser.add_argument(
        "--camera-id",
        "--cameraid",
        dest="camera_id",
        type=int,
        default=1,
        help="ID camera cần lọc (mặc định: 1 theo tài liệu API)",
    )
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--start-time", dest="start_time", help="Thời gian bắt đầu (vd: '2026-09-08 13:00:00')")
    parser.add_argument("--end-time", dest="end_time", help="Thời gian kết thúc (vd: '2026-09-08 14:00:00')")
    parser.add_argument("--search", dest="search", help="Từ khóa tìm kiếm theo tên file hoặc URL")
    args = parser.parse_args()

    if args.limit < 1 or args.page < 1:
        parser.error("--limit và --page phải >= 1")
    if args.camera_id is not None and args.camera_id < 1:
        parser.error("--camera-id phải >= 1")

    with requests.Session() as session:
        login_response = session.post(
            f"{BASE_URL}/json/api/login.php",
            json={"membername": USERNAME, "memberpass": PASSWORD},
            timeout=30,
        )
        login_response.raise_for_status()
        login_data = parse_json(login_response.text)
        access_token = str(login_data.get("access_token") or "")
        if not login_data.get("success") or not access_token:
            raise RuntimeError(
                f"Đăng nhập thất bại: {login_data.get('message') or login_data}"
            )

        print("Đăng nhập thành công.")
        params = {"limit": args.limit, "page": args.page}
        if args.camera_id is not None:
            params["cameraid"] = args.camera_id
        if args.start_time:
            params["start_time"] = args.start_time
        if args.end_time:
            params["end_time"] = args.end_time

        list_response = session.get(
            f"{BASE_URL}/json/api/list_video_ai_pending.php",
            params=params,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=30,
        )
        list_response.raise_for_status()
        list_data = parse_json(list_response.text)
        if not list_data.get("success"):
            raise RuntimeError(
                f"Lấy danh sách thất bại: {list_data.get('message') or list_data}"
            )

    videos = list_data.get("data") or []
    if args.search:
        keyword = args.search.lower()
        videos = [
            v for v in videos
            if keyword in str(v.get("file_name", "")).lower()
            or keyword in str(v.get("url", "")).lower()
            or keyword in str(v.get("media_recordid", "")).lower()
        ]

    url_host = str(list_data.get("url_host") or BASE_URL)
    cam_info = f" (Camera ID: {args.camera_id})" if args.camera_id is not None else ""
    print(f"Có {len(videos)} video pending{cam_info}:")
    for video in videos:
        raw_url = str(video.get("url") or "")
        full_url = urljoin(url_host.rstrip("/") + "/", raw_url)
        cam_id = video.get("cameraid")
        cam_tag = f" [Cam {cam_id}]" if cam_id is not None else ""
        start = video.get("start_time") or "N/A"
        print(f"ID: {video.get('media_recordid')}{cam_tag} | Bắt đầu: {start} | {full_url}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except requests.RequestException as exc:
        print(f"Lỗi kết nối: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except (RuntimeError, ValueError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        raise SystemExit(1)
