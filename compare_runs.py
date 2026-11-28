#!/usr/bin/env python3
"""Compare two pipeline runs: obb_gpu2 (baseline) vs obb_affine (new)."""

import json
from pathlib import Path
import sys


def find_run_subfolder(run_dir: Path) -> Path:
    candidates = [p for p in run_dir.iterdir() if p.is_dir() and (p / "results.json").exists()]
    if not candidates:
        raise FileNotFoundError(f"No run subdirectory with results.json found in {run_dir}")
    # return the latest one if multiple
    return sorted(candidates, key=lambda p: p.stat().st_mtime)[-1]


def load_run(run_dir: Path) -> tuple[dict, list[dict], Path]:
    sub = find_run_subfolder(run_dir)
    perf_path = sub / "performance.json"
    results_path = sub / "results.json"
    perf = json.loads(perf_path.read_text(encoding="utf-8")) if perf_path.exists() else {}
    results = json.loads(results_path.read_text(encoding="utf-8")) if results_path.exists() else []
    return perf, results, sub


def analyze_run(perf: dict, results: list[dict]) -> dict:
    total_objects = len(results)
    by_class: dict[str, int] = {}
    known_plates: dict[int, str] = {}
    for obj in results:
        cls = obj.get("class", "unknown")
        by_class[cls] = by_class.get(cls, 0) + 1
        note = obj.get("note", "unknown")
        if note and note != "unknown":
            known_plates[obj["object_id"]] = note

    unique_plates = sorted(set(known_plates.values()))

    stages = perf.get("stages", {})
    models = perf.get("models", {})

    return {
        "frames": perf.get("frames_processed", 0),
        "elapsed_seconds": perf.get("elapsed_seconds", 0.0),
        "fps": perf.get("effective_fps", 0.0),
        "stages": {
            k: {
                "wall_seconds": v.get("wall_seconds", 0.0),
                "calls": v.get("calls", 0),
            }
            for k, v in stages.items()
        },
        "models": {
            k: {
                "wall_seconds": v.get("wall_seconds", 0.0),
                "calls": v.get("calls", 0),
                "images": v.get("images", 0),
            }
            for k, v in models.items()
        },
        "total_objects": total_objects,
        "by_class": by_class,
        "plates_read_count": len(known_plates),
        "unique_plates_count": len(unique_plates),
        "known_plates": known_plates,
        "unique_plates": unique_plates,
    }


def compare(base_dir: Path, new_dir: Path) -> str:
    perf1, res1, sub1 = load_run(base_dir)
    perf2, res2, sub2 = load_run(new_dir)

    a1 = analyze_run(perf1, res1)
    a2 = analyze_run(perf2, res2)

    lines = []
    lines.append("=" * 70)
    lines.append("         BÁO CÁO SO SÁNH: OBB_GPU2 (GỐC) vs OBB_AFFINE (MỚI)")
    lines.append("=" * 70)
    lines.append(f"Thư mục cũ : {sub1.name}")
    lines.append(f"Thư mục mới: {sub2.name}")
    lines.append("-" * 70)

    lines.append("1. HIỆU NĂNG & TỐC ĐỘ:")
    lines.append(f"  - Số frame xử lý        : {a1['frames']} vs {a2['frames']}")
    lines.append(f"  - Tổng thời gian (s)    : {a1['elapsed_seconds']:.2f}s vs {a2['elapsed_seconds']:.2f}s")
    lines.append(f"  - Tốc độ trung bình FPS : {a1['fps']:.2f} FPS vs {a2['fps']:.2f} FPS")

    lines.append("\n  Chi tiết các giai đoạn (Stage wall seconds):")
    all_stages = sorted(set(a1["stages"].keys()) | set(a2["stages"].keys()))
    for stg in all_stages:
        t1 = a1["stages"].get(stg, {}).get("wall_seconds", 0.0)
        t2 = a2["stages"].get(stg, {}).get("wall_seconds", 0.0)
        diff = t2 - t1
        sign = "+" if diff >= 0 else ""
        lines.append(f"    * {stg:<22}: {t1:8.2f}s vs {t2:8.2f}s ({sign}{diff:.2f}s)")

    lines.append("\n2. KẾT QUẢ ĐỌC BIỂN SỐ:")
    lines.append(f"  - Tổng số xe (tracks)   : {a1['total_objects']} vs {a2['total_objects']}")
    lines.append(f"  - Số track đọc ra biển  : {a1['plates_read_count']} vs {a2['plates_read_count']}")
    lines.append(f"  - Biển số duy nhất      : {a1['unique_plates_count']} vs {a2['unique_plates_count']}")

    # Check plate differences
    p1 = a1["known_plates"]
    p2 = a2["known_plates"]

    common_ids = sorted(set(p1.keys()) & set(p2.keys()))
    same_plate = [oid for oid in common_ids if p1[oid] == p2[oid]]
    diff_plate = [oid for oid in common_ids if p1[oid] != p2[oid]]
    only_in_1 = sorted(set(p1.keys()) - set(p2.keys()))
    only_in_2 = sorted(set(p2.keys()) - set(p1.keys()))

    lines.append(f"  - Số xe cùng đọc ra biển: {len(common_ids)}")
    lines.append(f"    + Khớp hoàn toàn ký tự : {len(same_plate)}")
    lines.append(f"    + Khác biệt ký tự      : {len(diff_plate)}")
    lines.append(f"  - Chỉ đọc được ở bản cũ  : {len(only_in_1)} xe")
    lines.append(f"  - Mới đọc thêm ở bản mới : {len(only_in_2)} xe")

    if diff_plate:
        lines.append("\n  So sánh các trường hợp đọc khác nhau (Cùng track ID):")
        for oid in diff_plate:
            lines.append(f"    Track #{oid:<5}: [Cũ: {p1[oid]:<12}] -> [Mới: {p2[oid]:<12}]")

    if only_in_2:
        lines.append("\n  Các biển mới đọc được thêm ở bản mới (Bản cũ unknown):")
        for oid in only_in_2:
            lines.append(f"    Track #{oid:<5}: {p2[oid]}")

    if only_in_1:
        lines.append("\n  Các biển bản cũ đọc được mà bản mới không đọc được:")
        for oid in only_in_1:
            lines.append(f"    Track #{oid:<5}: {p1[oid]}")

    lines.append("=" * 70)
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python compare_runs.py <baseline-run-dir> <candidate-run-dir>")
    b_dir = Path(sys.argv[1])
    n_dir = Path(sys.argv[2])
    output = compare(b_dir, n_dir)
    print(output)
