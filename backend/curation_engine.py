import ctypes
import hashlib
import json
import os
import shutil
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import cv2
import numpy as np

from .config import (
    DEFAULT_QUALITY_PRESET,
    IMAGE_EXTENSIONS,
    QUALITY_PRESETS,
    THUMBS_DIR,
    VIDEO_EXTENSIONS,
)
from .database import (
    db_cursor,
    extract_main_folder_name,
    get_curation_stats,
    get_setting,
    set_setting,
)
from .face_engine import load_image_bgr, save_thumbnail
from .sorter import _resolve_unique_dest_path, sanitize_folder_name

ISSUE_LABELS: Dict[str, str] = {
    "blur": "Blur / Tidak Fokus",
    "dark": "Terlalu Gelap",
    "overexposed": "Terlalu Terang / Silau",
    "low_contrast": "Polos / Kepencet",
    "low_res": "Resolusi Kecil",
    "corrupt": "File Rusak / Tidak Terbaca",
    "duplicate": "Duplikat / Burst Mirip",
}

ISSUE_FOLDER_NAMES: Dict[str, str] = {
    "corrupt": "File_Rusak",
    "blur": "Blur",
    "dark": "Terlalu_Gelap",
    "overexposed": "Terlalu_Terang",
    "low_contrast": "Polos_Kepencet",
    "low_res": "Resolusi_Kecil",
    "duplicate": "Duplikat_Burst",
}

ALL_MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS


def get_quality_settings() -> Dict[str, Any]:
    preset_id = get_setting("quality_preset", DEFAULT_QUALITY_PRESET)
    if preset_id not in QUALITY_PRESETS:
        preset_id = DEFAULT_QUALITY_PRESET
    base = dict(QUALITY_PRESETS[preset_id])

    raw_custom = get_setting("quality_thresholds_json", "")
    is_custom = False
    if raw_custom:
        try:
            overrides = json.loads(raw_custom)
            if isinstance(overrides, dict):
                for k in (
                    "blur_unusable",
                    "blur_review",
                    "dark_unusable",
                    "dark_review",
                    "bright_unusable",
                    "bright_review",
                    "contrast_unusable",
                    "contrast_review",
                    "min_short_side",
                    "dup_hamming_unusable",
                    "dup_hamming_review",
                ):
                    if k in overrides and overrides[k] is not None:
                        base[k] = float(overrides[k]) if k != "min_short_side" and not k.startswith("dup_") else int(overrides[k])
                        is_custom = True
        except Exception:
            pass

    return {
        "preset": preset_id,
        "is_custom": is_custom,
        "thresholds": {
            "blur_unusable": float(base["blur_unusable"]),
            "blur_review": float(base["blur_review"]),
            "dark_unusable": float(base["dark_unusable"]),
            "dark_review": float(base["dark_review"]),
            "bright_unusable": float(base["bright_unusable"]),
            "bright_review": float(base["bright_review"]),
            "contrast_unusable": float(base["contrast_unusable"]),
            "contrast_review": float(base["contrast_review"]),
            "min_short_side": int(base["min_short_side"]),
            "dup_hamming_unusable": int(base["dup_hamming_unusable"]),
            "dup_hamming_review": int(base["dup_hamming_review"]),
        },
        "presets": list(QUALITY_PRESETS.values()),
    }


def save_quality_settings(
    preset_id: Optional[str] = None,
    custom_thresholds: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if preset_id and preset_id in QUALITY_PRESETS:
        set_setting("quality_preset", preset_id)
        if custom_thresholds is None:
            set_setting("quality_thresholds_json", "")
    if custom_thresholds is not None:
        cleaned: Dict[str, Any] = {}
        for k, v in custom_thresholds.items():
            if v is not None:
                cleaned[k] = v
        set_setting("quality_thresholds_json", json.dumps(cleaned) if cleaned else "")
    return get_quality_settings()


def _make_media_thumb_filename(file_path: str, mtime: float, is_video: bool) -> str:
    prefix = "vid_" if is_video else ""
    h = hashlib.md5(f"{file_path}|{mtime}".encode("utf-8", errors="ignore")).hexdigest()
    return f"{prefix}{h}.jpg"


def _compute_dhash_hex(gray: np.ndarray) -> str:
    """Compute 64-bit difference hash (9x8 grayscale -> 16-char hex string)."""
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(bool(b))
    return f"{bits:016x}"


def _compute_color_hist(bgr_small: np.ndarray) -> bytes:
    """Compute compact normalized 48-bin HSV histogram (H:16, S:16, V:16) as float32 bytes."""
    hsv = cv2.cvtColor(bgr_small, cv2.COLOR_BGR2HSV)
    h_hist = cv2.calcHist([hsv], [0], None, [16], [0, 180]).flatten()
    s_hist = cv2.calcHist([hsv], [1], None, [16], [0, 256]).flatten()
    v_hist = cv2.calcHist([hsv], [2], None, [16], [0, 256]).flatten()
    vec = np.concatenate([h_hist, s_hist, v_hist]).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tobytes()


def analyze_frame_bgr(bgr: np.ndarray) -> Dict[str, Any]:
    """Compute resolution-normalized sharpness, exposure, contrast, edge density, dHash, and color hist."""
    h, w = bgr.shape[:2]
    max_side = max(h, w)
    if max_side > 640:
        scale = 640.0 / float(max_side)
        work = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    else:
        work = bgr

    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    wh, ww = gray.shape[:2]

    # Sharpness: max of full-frame Laplacian var and center-60% weighted Laplacian var
    # Prevents portraits with nice bokeh background from being falsely marked as blurry.
    lap_full = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    y1, y2 = int(wh * 0.2), max(int(wh * 0.8), int(wh * 0.2) + 1)
    x1, x2 = int(ww * 0.2), max(int(ww * 0.8), int(ww * 0.2) + 1)
    center_gray = gray[y1:y2, x1:x2]
    lap_center = float(cv2.Laplacian(center_gray, cv2.CV_64F).var()) if center_gray.size > 16 else lap_full
    blur_score = round(max(lap_full, lap_center * 1.12), 2)

    # Exposure / brightness
    brightness = round(float(np.mean(gray)), 2)
    dark_ratio = round(float(np.mean(gray < 32)), 4)
    bright_ratio = round(float(np.mean(gray > 238)), 4)

    # Contrast & Edge density (catches pocket shots, lens cap, plain wall/floor)
    contrast_score = round(float(np.std(gray)), 2)
    edges = cv2.Canny(gray, 50, 150)
    edge_density = round(float(np.mean(edges > 0)), 4)

    dhash = _compute_dhash_hex(gray)
    hist_bytes = _compute_color_hist(work)

    return {
        "blur_score": blur_score,
        "brightness": brightness,
        "dark_ratio": dark_ratio,
        "bright_ratio": bright_ratio,
        "contrast_score": contrast_score,
        "edge_density": edge_density,
        "dhash": dhash,
        "color_hist": hist_bytes,
    }


def analyze_video_file(video_path: Path, thumb_dest: Path) -> Dict[str, Any]:
    """Sample up to 5 frames across a video file using OpenCV, compute aggregate quality metrics, and save thumbnail."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {
            "is_corrupt": 1,
            "width": 0,
            "height": 0,
            "duration_sec": 0.0,
            "blur_score": 0.0,
            "brightness": 0.0,
            "dark_ratio": 1.0,
            "bright_ratio": 0.0,
            "contrast_score": 0.0,
            "edge_density": 0.0,
            "dhash": "",
            "color_hist": None,
            "thumb_saved": False,
        }

    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = round(frame_count / fps, 2) if (fps > 0.1 and frame_count > 0) else 0.0

        # Sample positions (avoid black intro/outro frames at 0% and 100%)
        sample_metrics: List[Dict[str, Any]] = []
        best_thumb_frame: Optional[np.ndarray] = None
        best_thumb_rank = -1.0

        if frame_count > 10:
            ratios = [0.15, 0.35, 0.50, 0.68, 0.85]
            indices = sorted({min(frame_count - 1, max(0, int(frame_count * r))) for r in ratios})
            for idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, frame = cap.read()
                if ok and frame is not None and frame.size > 0:
                    if width == 0 or height == 0:
                        height, width = frame.shape[:2]
                    m = analyze_frame_bgr(frame)
                    sample_metrics.append(m)
                    # Pick most informative/brightest sharp frame for thumbnail
                    rank = min(m["blur_score"], 400.0) * 0.5 + (128.0 - abs(m["brightness"] - 128.0)) + m["contrast_score"]
                    if rank > best_thumb_rank:
                        best_thumb_rank = rank
                        best_thumb_frame = frame.copy()
        else:
            # Fallback sequential read for short/streaming-header videos
            for _ in range(5):
                ok, frame = cap.read()
                if not ok or frame is None or frame.size == 0:
                    break
                if width == 0 or height == 0:
                    height, width = frame.shape[:2]
                m = analyze_frame_bgr(frame)
                sample_metrics.append(m)
                if best_thumb_frame is None:
                    best_thumb_frame = frame.copy()

        if not sample_metrics:
            return {
                "is_corrupt": 1,
                "width": width,
                "height": height,
                "duration_sec": duration_sec,
                "blur_score": 0.0,
                "brightness": 0.0,
                "dark_ratio": 1.0,
                "bright_ratio": 0.0,
                "contrast_score": 0.0,
                "edge_density": 0.0,
                "dhash": "",
                "color_hist": None,
                "thumb_saved": False,
            }

        thumb_saved = False
        if best_thumb_frame is not None and not thumb_dest.exists():
            try:
                save_thumbnail(best_thumb_frame, thumb_dest)
                thumb_saved = True
            except Exception:
                thumb_saved = False
        elif thumb_dest.exists():
            thumb_saved = True

        # Aggregate metrics robustly using median (single blurry pan doesn't fail whole clip)
        blurs = sorted(m["blur_score"] for m in sample_metrics)
        # Use upper-median for blur so a video with mostly sharp content passes
        rep_blur = blurs[len(blurs) // 2]
        rep_bright = float(np.median([m["brightness"] for m in sample_metrics]))
        rep_dark = float(np.median([m["dark_ratio"] for m in sample_metrics]))
        rep_over = float(np.median([m["bright_ratio"] for m in sample_metrics]))
        rep_contrast = float(np.median([m["contrast_score"] for m in sample_metrics]))
        rep_edge = float(np.median([m["edge_density"] for m in sample_metrics]))

        # Use the representative middle frame's dHash and color histogram
        mid_m = sample_metrics[len(sample_metrics) // 2]

        return {
            "is_corrupt": 0,
            "width": width,
            "height": height,
            "duration_sec": duration_sec,
            "blur_score": round(rep_blur, 2),
            "brightness": round(rep_bright, 2),
            "dark_ratio": round(rep_dark, 4),
            "bright_ratio": round(rep_over, 4),
            "contrast_score": round(rep_contrast, 2),
            "edge_density": round(rep_edge, 4),
            "dhash": mid_m["dhash"],
            "color_hist": mid_m["color_hist"],
            "thumb_saved": thumb_saved,
        }
    finally:
        cap.release()


def classify_item_metrics(
    row: Dict[str, Any],
    th: Dict[str, Any],
) -> Tuple[float, List[str], str]:
    """Pure classification from raw stored metrics -> (quality_score 0..100, issues, auto_status)."""
    if int(row.get("is_corrupt") or 0) == 1 or int(row.get("file_size") or 0) == 0:
        return 0.0, ["corrupt"], "unusable"

    w = int(row["width"]) if row.get("width") is not None else 0
    h = int(row["height"]) if row.get("height") is not None else 0
    media_type = row.get("media_type") or "photo"
    blur = float(row["blur_score"]) if row.get("blur_score") is not None else 0.0
    brightness = float(row["brightness"]) if row.get("brightness") is not None else 128.0
    dark_ratio = float(row["dark_ratio"]) if row.get("dark_ratio") is not None else 0.0
    bright_ratio = float(row["bright_ratio"]) if row.get("bright_ratio") is not None else 0.0
    contrast = float(row["contrast_score"]) if row.get("contrast_score") is not None else 50.0
    edge_density = float(row["edge_density"]) if row.get("edge_density") is not None else 0.05

    score = 100.0
    issues: List[str] = []
    severe_count = 0
    review_count = 0

    # Video frames naturally have slightly lower Laplacian variance due to compression/motion
    blur_factor = 0.72 if media_type == "video" else 1.0
    blur_u = float(th["blur_unusable"]) * blur_factor
    blur_r = float(th["blur_review"]) * blur_factor

    # 1. Blur check
    if blur < blur_u:
        issues.append("blur")
        severe_count += 1
        penalty = 45.0 + max(0.0, (blur_u - blur) / max(1.0, blur_u)) * 25.0
        score -= penalty
    elif blur < blur_r:
        issues.append("blur")
        review_count += 1
        ratio = (blur_r - blur) / max(1.0, blur_r - blur_u)
        score -= 16.0 + ratio * 18.0

    # 2. Darkness check
    dark_u = float(th["dark_unusable"])
    dark_r = float(th["dark_review"])
    if brightness < dark_u or (brightness < dark_r and dark_ratio > 0.76):
        issues.append("dark")
        severe_count += 1
        score -= 42.0 + max(0.0, (dark_u - brightness) / max(1.0, dark_u)) * 20.0
    elif brightness < dark_r or dark_ratio > 0.62:
        issues.append("dark")
        review_count += 1
        score -= 18.0

    # 3. Overexposure / Glare check
    bright_u = float(th["bright_unusable"])
    bright_r = float(th["bright_review"])
    if brightness > bright_u or (brightness > bright_r and bright_ratio > 0.58):
        issues.append("overexposed")
        severe_count += 1
        score -= 42.0
    elif brightness > bright_r or bright_ratio > 0.42:
        issues.append("overexposed")
        review_count += 1
        score -= 18.0

    # 4. Low contrast / Pocket / Blank shot check
    cont_u = float(th["contrast_unusable"])
    cont_r = float(th["contrast_review"])
    if contrast < cont_u or (contrast < cont_r and edge_density < 0.006):
        issues.append("low_contrast")
        severe_count += 1
        score -= 45.0
    elif contrast < cont_r and edge_density < 0.015:
        issues.append("low_contrast")
        review_count += 1
        score -= 16.0

    # 5. Low resolution check
    min_short = int(th["min_short_side"])
    short_side = min(w, h) if (w > 0 and h > 0) else 0
    if short_side > 0 and short_side < min_short:
        issues.append("low_res")
        if short_side < max(160, min_short // 2):
            severe_count += 1
            score -= 35.0
        else:
            review_count += 1
            score -= 15.0

    score = round(max(0.0, min(100.0, score)), 1)

    if severe_count > 0 or score < 45.0:
        auto_status = "unusable"
    elif review_count > 0 or score < 72.0:
        auto_status = "review"
    else:
        auto_status = "good"

    return score, issues, auto_status


def _hamming_distance_int(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def recompute_all_classifications(custom_settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Re-classify all stored curation_items and re-cluster duplicates instantaneously from DB metrics."""
    settings = custom_settings or get_quality_settings()
    th = settings["thresholds"]
    max_hamming_review = int(th["dup_hamming_review"])
    max_hamming_unusable = int(th["dup_hamming_unusable"])

    with db_cursor() as (_, cur):
        rows = cur.execute(
            """
            SELECT id, parent_folder_name, media_type, file_size, width, height,
                   blur_score, brightness, dark_ratio, bright_ratio,
                   contrast_score, edge_density, is_corrupt, dhash, color_hist
            FROM curation_items
            ORDER BY parent_folder_name COLLATE NOCASE ASC, id ASC
            """
        ).fetchall()

    items_by_folder: Dict[str, List[Dict[str, Any]]] = {}
    base_results: Dict[int, Dict[str, Any]] = {}

    for r in rows:
        d = dict(r)
        iid = int(d["id"])
        score, issues, auto_status = classify_item_metrics(d, th)
        base_results[iid] = {
            "score": score,
            "issues": issues,
            "auto_status": auto_status,
            "dup_group_id": None,
            "is_dup_best": 0,
            "dup_distance": 0,
        }
        # Only cluster non-corrupt items with valid dhash
        if int(d["is_corrupt"] or 0) == 0 and d["dhash"] and len(d["dhash"]) == 16:
            d["_hash_int"] = int(d["dhash"], 16)
            if d["color_hist"]:
                d["_hist_vec"] = np.frombuffer(d["color_hist"], dtype=np.float32)
            else:
                d["_hist_vec"] = None
            d["_score"] = score
            key = f"{d['parent_folder_name']}|{d['media_type']}"
            items_by_folder.setdefault(key, []).append(d)

    # Cluster duplicates/bursts within each (parent_folder, media_type) using Union-Find
    dup_groups_total = 0
    dup_redundant_total = 0

    for folder_key, group_items in items_by_folder.items():
        n = len(group_items)
        if n < 2:
            continue

        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        # Pairwise comparison inside folder (fast: int XOR bit_count in Python 3.10+)
        # Cap pathological mega-folders using hash-prefix bucketing if n > 1200
        pair_dists: Dict[Tuple[int, int], int] = {}
        if n <= 1200:
            hashes = [it["_hash_int"] for it in group_items]
            hists = [it["_hist_vec"] for it in group_items]
            for i in range(n):
                hi = hashes[i]
                hvi = hists[i]
                for j in range(i + 1, n):
                    dist = (hi ^ hashes[j]).bit_count()
                    if dist <= max_hamming_review:
                        # Confirm with color histogram dot product (both L2-normalized)
                        hvj = hists[j]
                        if hvi is not None and hvj is not None and hvi.shape == hvj.shape:
                            sim = float(np.dot(hvi, hvj))
                            if sim < 0.86:
                                continue
                        union(i, j)
                        pair_dists[(i, j)] = dist
                        pair_dists[(j, i)] = dist
        else:
            # Multi-band LSH (4 bands of 16 bits): guaranteed to catch Hamming <= 3 and most <= 7
            buckets: Dict[Tuple[int, int], List[int]] = {}
            hashes = [it["_hash_int"] for it in group_items]
            hists = [it["_hist_vec"] for it in group_items]
            for idx, hval in enumerate(hashes):
                for b in range(4):
                    band_val = (hval >> (b * 16)) & 0xFFFF
                    buckets.setdefault((b, band_val), []).append(idx)
            checked: Set[Tuple[int, int]] = set()
            for cand_list in buckets.values():
                if len(cand_list) < 2 or len(cand_list) > 250:
                    continue
                for a_pos in range(len(cand_list)):
                    i = cand_list[a_pos]
                    for b_pos in range(a_pos + 1, len(cand_list)):
                        j = cand_list[b_pos]
                        key_pair = (i, j) if i < j else (j, i)
                        if key_pair in checked:
                            continue
                        checked.add(key_pair)
                        dist = (hashes[i] ^ hashes[j]).bit_count()
                        if dist <= max_hamming_review:
                            hvi, hvj = hists[i], hists[j]
                            if hvi is not None and hvj is not None and hvi.shape == hvj.shape:
                                if float(np.dot(hvi, hvj)) < 0.86:
                                    continue
                            union(i, j)
                            pair_dists[(i, j)] = dist
                            pair_dists[(j, i)] = dist

        clusters: Dict[int, List[int]] = {}
        for idx in range(n):
            clusters.setdefault(find(idx), []).append(idx)

        for root_idx, member_indices in clusters.items():
            if len(member_indices) < 2:
                continue
            dup_groups_total += 1
            # Rank members: highest quality score, then sharpest (blur_score), then pixel area, then file size
            member_indices.sort(
                key=lambda idx: (
                    group_items[idx]["_score"],
                    float(group_items[idx]["blur_score"] or 0.0),
                    int(group_items[idx]["width"] or 0) * int(group_items[idx]["height"] or 0),
                    int(group_items[idx]["file_size"] or 0),
                ),
                reverse=True,
            )
            best_idx = member_indices[0]
            best_id = int(group_items[best_idx]["id"])
            group_code = f"G{best_id}"

            base_results[best_id]["dup_group_id"] = group_code
            base_results[best_id]["is_dup_best"] = 1
            base_results[best_id]["dup_distance"] = 0

            best_hash = group_items[best_idx]["_hash_int"]
            for m_idx in member_indices[1:]:
                mid = int(group_items[m_idx]["id"])
                dist = (best_hash ^ group_items[m_idx]["_hash_int"]).bit_count()
                res = base_results[mid]
                res["dup_group_id"] = group_code
                res["is_dup_best"] = 0
                res["dup_distance"] = dist
                if "duplicate" not in res["issues"]:
                    res["issues"].append("duplicate")
                dup_redundant_total += 1

                if dist <= max_hamming_unusable:
                    res["score"] = min(res["score"], 38.0)
                    res["auto_status"] = "unusable"
                else:
                    res["score"] = min(res["score"], 62.0)
                    if res["auto_status"] == "good":
                        res["auto_status"] = "review"

    # Batch write updated classifications to DB
    updates = [
        (
            res["score"],
            json.dumps(res["issues"]),
            res["auto_status"],
            res["dup_group_id"],
            res["is_dup_best"],
            res["dup_distance"],
            iid,
        )
        for iid, res in base_results.items()
    ]
    if updates:
        with db_cursor() as (_, cur):
            cur.executemany(
                """
                UPDATE curation_items
                SET quality_score = ?,
                    issues_json = ?,
                    auto_status = ?,
                    dup_group_id = ?,
                    is_dup_best = ?,
                    dup_distance = ?
                WHERE id = ?
                """,
                updates,
            )

    return {
        "evaluated": len(updates),
        "dup_groups": dup_groups_total,
        "dup_redundant": dup_redundant_total,
        "stats": get_curation_stats(),
    }


def _iter_media_files(root_dir: Path) -> List[Tuple[Path, str]]:
    """Walk directory recursively returning (Path, 'photo'|'video') sorted."""
    files: List[Tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".")
            and d.lower() not in {"$recycle.bin", "system volume information", "__pycache__"}
        ]
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext in IMAGE_EXTENSIONS:
                files.append((Path(dirpath) / fname, "photo"))
            elif ext in VIDEO_EXTENSIONS:
                files.append((Path(dirpath) / fname, "video"))
    files.sort(key=lambda x: str(x[0]))
    return files


class CurationAnalyzer:
    """Background worker that analyzes photos & videos for blur, exposure, contrast, corruption, and duplicates."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "running": False,
            "phase": "idle",  # idle | indexing | analyzing | clustering | done | cancelled | error
            "message": "Siap menganalisis kualitas foto & video.",
            "folder_id": None,
            "total_files": 0,
            "processed_files": 0,
            "skipped_files": 0,
            "analyzed_files": 0,
            "photos_found": 0,
            "videos_found": 0,
            "failed_files": 0,
            "current_file": "",
            "started_at": None,
            "finished_at": None,
            "elapsed_seconds": 0.0,
            "error": None,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            snap = dict(self._state)
            if snap["running"] and snap["started_at"]:
                snap["elapsed_seconds"] = round(time.time() - snap["started_at"], 1)
            return snap

    def cancel(self) -> bool:
        with self._lock:
            if not self._state["running"]:
                return False
            self._cancel_event.set()
            self._state["message"] = "Menghentikan analisis kualitas..."
            return True

    def start_analyze(self, folder_id: Optional[int] = None, force_rescan: bool = False) -> Dict[str, Any]:
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Analisis kualitas sedang berjalan. Tunggu selesai atau hentikan terlebih dahulu.")

            with db_cursor() as (_, cur):
                if folder_id is not None:
                    rows = cur.execute(
                        "SELECT id, path, name FROM source_folders WHERE id = ?",
                        (folder_id,),
                    ).fetchall()
                else:
                    rows = cur.execute(
                        "SELECT id, path, name FROM source_folders ORDER BY id ASC"
                    ).fetchall()

            folders = [dict(r) for r in rows]
            if not folders:
                raise ValueError("Belum ada folder sumber foto/video yang ditambahkan. Tambahkan folder di menu Folder & Pindai.")

            self._cancel_event.clear()
            self._state.update(
                {
                    "running": True,
                    "phase": "indexing",
                    "message": "Mengumpulkan daftar file foto & video...",
                    "folder_id": folder_id,
                    "total_files": 0,
                    "processed_files": 0,
                    "skipped_files": 0,
                    "analyzed_files": 0,
                    "photos_found": 0,
                    "videos_found": 0,
                    "failed_files": 0,
                    "current_file": "",
                    "started_at": time.time(),
                    "finished_at": None,
                    "elapsed_seconds": 0.0,
                    "error": None,
                }
            )

            self._thread = threading.Thread(
                target=self._run,
                args=(folders, force_rescan),
                daemon=True,
                name="CurationAnalyzer",
            )
            self._thread.start()
            return self.get_status()

    def _run(self, folders: List[Dict[str, Any]], force_rescan: bool) -> None:
        try:
            folder_media: List[Tuple[Dict[str, Any], List[Tuple[Path, str]]]] = []
            total_files = 0
            photos_cnt = 0
            videos_cnt = 0
            for f in folders:
                root = Path(f["path"])
                if not root.exists() or not root.is_dir():
                    continue
                items = _iter_media_files(root)
                folder_media.append((f, items))
                total_files += len(items)
                for _, mt in items:
                    if mt == "video":
                        videos_cnt += 1
                    else:
                        photos_cnt += 1

            with self._lock:
                self._state.update(
                    {
                        "phase": "analyzing",
                        "total_files": total_files,
                        "photos_found": photos_cnt,
                        "videos_found": videos_cnt,
                        "message": f"Menganalisis kualitas {photos_cnt} foto & {videos_cnt} video...",
                    }
                )

            settings = get_quality_settings()
            th = settings["thresholds"]

            for folder_info, media_list in folder_media:
                fid = int(folder_info["id"])
                root_path = Path(folder_info["path"]).resolve()

                with db_cursor() as (_, cur):
                    existing_rows = cur.execute(
                        "SELECT id, file_path, file_size, file_mtime, thumb_path FROM curation_items WHERE source_folder_id = ?",
                        (fid,),
                    ).fetchall()
                    photo_rows = cur.execute(
                        "SELECT id, file_path, thumb_path FROM photos WHERE source_folder_id = ?",
                        (fid,),
                    ).fetchall()

                existing_map = {os.path.normcase(r["file_path"]): dict(r) for r in existing_rows}
                photo_map = {os.path.normcase(r["file_path"]): dict(r) for r in photo_rows}
                seen_norm_paths: Set[str] = set()

                for media_path, media_type in media_list:
                    if self._cancel_event.is_set():
                        break

                    abs_str = str(media_path.resolve())
                    norm_str = os.path.normcase(abs_str)
                    seen_norm_paths.add(norm_str)

                    with self._lock:
                        self._state["current_file"] = f"{media_path.parent.name}\\{media_path.name}"

                    try:
                        stat = media_path.stat()
                        f_size = int(stat.st_size)
                        f_mtime = float(stat.st_mtime)
                    except OSError:
                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["failed_files"] += 1
                        continue

                    existing = existing_map.get(norm_str)
                    if (
                        existing
                        and not force_rescan
                        and int(existing["file_size"]) == f_size
                        and abs(float(existing["file_mtime"]) - f_mtime) < 1.0
                        and (not existing["thumb_path"] or (THUMBS_DIR / existing["thumb_path"]).exists())
                    ):
                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["skipped_files"] += 1
                        continue

                    parent_folder_name, rel_parent = extract_main_folder_name(media_path, root_path)
                    linked_photo = photo_map.get(norm_str)
                    linked_photo_id = int(linked_photo["id"]) if linked_photo else None

                    thumb_name = (
                        linked_photo["thumb_path"]
                        if (linked_photo and linked_photo.get("thumb_path") and (THUMBS_DIR / linked_photo["thumb_path"]).exists())
                        else _make_media_thumb_filename(abs_str, f_mtime, media_type == "video")
                    )
                    thumb_dest = THUMBS_DIR / thumb_name

                    if media_type == "video":
                        res = analyze_video_file(media_path, thumb_dest)
                        if not res.get("thumb_saved"):
                            thumb_name = ""
                        width = int(res["width"])
                        height = int(res["height"])
                        duration_sec = float(res["duration_sec"])
                        is_corrupt = int(res["is_corrupt"])
                        blur_score = float(res["blur_score"])
                        brightness = float(res["brightness"])
                        dark_ratio = float(res["dark_ratio"])
                        bright_ratio = float(res["bright_ratio"])
                        contrast_score = float(res["contrast_score"])
                        edge_density = float(res["edge_density"])
                        dhash = res["dhash"]
                        color_hist = res["color_hist"]
                    else:
                        duration_sec = 0.0
                        try:
                            bgr, width, height = load_image_bgr(media_path)
                            if not thumb_dest.exists():
                                save_thumbnail(bgr, thumb_dest)
                            m = analyze_frame_bgr(bgr)
                            is_corrupt = 0
                            blur_score = m["blur_score"]
                            brightness = m["brightness"]
                            dark_ratio = m["dark_ratio"]
                            bright_ratio = m["bright_ratio"]
                            contrast_score = m["contrast_score"]
                            edge_density = m["edge_density"]
                            dhash = m["dhash"]
                            color_hist = m["color_hist"]
                        except Exception:
                            is_corrupt = 1
                            width = 0
                            height = 0
                            thumb_name = ""
                            blur_score = 0.0
                            brightness = 0.0
                            dark_ratio = 1.0
                            bright_ratio = 0.0
                            contrast_score = 0.0
                            edge_density = 0.0
                            dhash = ""
                            color_hist = None

                    metric_row = {
                        "is_corrupt": is_corrupt,
                        "file_size": f_size,
                        "width": width,
                        "height": height,
                        "media_type": media_type,
                        "blur_score": blur_score,
                        "brightness": brightness,
                        "dark_ratio": dark_ratio,
                        "bright_ratio": bright_ratio,
                        "contrast_score": contrast_score,
                        "edge_density": edge_density,
                    }
                    q_score, issues, auto_status = classify_item_metrics(metric_row, th)

                    with db_cursor() as (_, cur):
                        cur.execute(
                            """
                            INSERT INTO curation_items (
                                source_folder_id, photo_id, file_path, filename, parent_folder_name,
                                relative_folder, media_type, file_size, file_mtime, width, height,
                                duration_sec, thumb_path, quality_score, blur_score, brightness,
                                dark_ratio, bright_ratio, contrast_score, edge_density, is_corrupt,
                                dhash, color_hist, issues_json, auto_status, analyzed_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(file_path) DO UPDATE SET
                                source_folder_id = excluded.source_folder_id,
                                photo_id = excluded.photo_id,
                                filename = excluded.filename,
                                parent_folder_name = excluded.parent_folder_name,
                                relative_folder = excluded.relative_folder,
                                media_type = excluded.media_type,
                                file_size = excluded.file_size,
                                file_mtime = excluded.file_mtime,
                                width = excluded.width,
                                height = excluded.height,
                                duration_sec = excluded.duration_sec,
                                thumb_path = excluded.thumb_path,
                                quality_score = excluded.quality_score,
                                blur_score = excluded.blur_score,
                                brightness = excluded.brightness,
                                dark_ratio = excluded.dark_ratio,
                                bright_ratio = excluded.bright_ratio,
                                contrast_score = excluded.contrast_score,
                                edge_density = excluded.edge_density,
                                is_corrupt = excluded.is_corrupt,
                                dhash = excluded.dhash,
                                color_hist = excluded.color_hist,
                                issues_json = excluded.issues_json,
                                auto_status = excluded.auto_status,
                                analyzed_at = CURRENT_TIMESTAMP
                            """,
                            (
                                fid,
                                linked_photo_id,
                                abs_str,
                                media_path.name,
                                parent_folder_name,
                                rel_parent,
                                media_type,
                                f_size,
                                f_mtime,
                                width,
                                height,
                                duration_sec,
                                thumb_name,
                                q_score,
                                blur_score,
                                brightness,
                                dark_ratio,
                                bright_ratio,
                                contrast_score,
                                edge_density,
                                is_corrupt,
                                dhash,
                                color_hist,
                                json.dumps(issues),
                                auto_status,
                            ),
                        )

                    with self._lock:
                        self._state["processed_files"] += 1
                        self._state["analyzed_files"] += 1

                # Remove stale deleted records (with anti-wipe guard for unmounted drives)
                if not self._cancel_event.is_set():
                    stale_ids = [
                        info["id"]
                        for norm_p, info in existing_map.items()
                        if norm_p not in seen_norm_paths
                    ]
                    existing_count = len(existing_map)
                    should_block_wipe = (
                        existing_count >= 10
                        and stale_ids
                        and (len(seen_norm_paths) == 0 or (len(stale_ids) / float(existing_count)) > 0.25)
                    )
                    if stale_ids and not should_block_wipe:
                        with db_cursor() as (_, cur):
                            cur.executemany(
                                "DELETE FROM curation_items WHERE id = ?",
                                [(cid,) for cid in stale_ids],
                            )

                if self._cancel_event.is_set():
                    break

            # Step 2: Cluster duplicates / burst shots across all analyzed items
            if not self._cancel_event.is_set():
                with self._lock:
                    self._state["phase"] = "clustering"
                    self._state["current_file"] = ""
                    self._state["message"] = "Mendeteksi foto/video duplikat & burst shot..."
                recompute_all_classifications(settings)

            with self._lock:
                elapsed = round(time.time() - (self._state["started_at"] or time.time()), 1)
                self._state["running"] = False
                self._state["finished_at"] = time.time()
                self._state["elapsed_seconds"] = elapsed
                self._state["current_file"] = ""
                if self._cancel_event.is_set():
                    self._state["phase"] = "cancelled"
                    self._state["message"] = (
                        f"Analisis dihentikan ({self._state['processed_files']}/{self._state['total_files']} file)."
                    )
                else:
                    self._state["phase"] = "done"
                    self._state["message"] = (
                        f"Selesai! {self._state['analyzed_files']} file baru dianalisis, "
                        f"{self._state['skipped_files']} dilewati (cache)."
                    )
        except Exception as e:
            with self._lock:
                elapsed = round(time.time() - (self._state["started_at"] or time.time()), 1)
                self._state["running"] = False
                self._state["phase"] = "error"
                self._state["error"] = str(e)
                self._state["elapsed_seconds"] = elapsed
                self._state["message"] = f"Gagal menganalisis kualitas: {e}"


# --- Safe Manual Deletion to Windows Recycle Bin ---

class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", wintypes.LPVOID),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


_FO_DELETE = 3
_FOF_SILENT = 0x0004
_FOF_NOCONFIRMATION = 0x0010
_FOF_ALLOWUNDO = 0x0040
_FOF_NOERRORUI = 0x0400


def _move_path_to_recycle_bin(file_path: Path) -> None:
    """Move a single file to the Windows Recycle Bin safely using Shell32 SHFileOperationW."""
    if os.name != "nt":
        raise RuntimeError("Recycle Bin Windows hanya tersedia di sistem operasi Windows.")
    full_path = str(file_path.resolve())
    # SHFileOperationW requires double-null terminated UTF-16 string
    p_from = ctypes.create_unicode_buffer(full_path + "\0\0")
    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = _FO_DELETE
    op.pFrom = ctypes.cast(p_from, wintypes.LPCWSTR)
    op.pTo = None
    op.fFlags = _FOF_ALLOWUNDO | _FOF_NOCONFIRMATION | _FOF_SILENT | _FOF_NOERRORUI
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = None

    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res != 0 or op.fAnyOperationsAborted:
        raise OSError(f"Windows Recycle Bin menolak pemindahan file (kode {res}).")


def delete_curation_items_to_recycle_bin(item_ids: List[int]) -> Dict[str, Any]:
    """Explicit manual user deletion: move selected files to Windows Recycle Bin and clean DB."""
    clean_ids = sorted({int(i) for i in item_ids if int(i) > 0})
    if not clean_ids:
        raise ValueError("Tidak ada file yang dipilih untuk dihapus.")

    with db_cursor() as (_, cur):
        placeholders = ",".join("?" for _ in clean_ids)
        rows = cur.execute(
            f"""
            SELECT id, photo_id, source_folder_id, file_path, filename, media_type, file_size, thumb_path
            FROM curation_items
            WHERE id IN ({placeholders})
            """,
            clean_ids,
        ).fetchall()

    deleted_ids: List[int] = []
    deleted_paths: List[str] = []
    missing_ids: List[int] = []
    errors: List[str] = []
    freed_bytes = 0
    photo_deleted = 0
    video_deleted = 0
    affected_source_folders: Set[int] = set()
    thumbs_to_remove: List[str] = []

    for r in rows:
        cid = int(r["id"])
        fp = Path(r["file_path"])
        if r["source_folder_id"] is not None:
            affected_source_folders.add(int(r["source_folder_id"]))

        if not fp.exists():
            # File already removed from disk; clean stale DB entry
            missing_ids.append(cid)
            deleted_paths.append(r["file_path"])
            if r["thumb_path"]:
                thumbs_to_remove.append(r["thumb_path"])
            continue

        try:
            fsize = fp.stat().st_size
        except OSError:
            fsize = int(r["file_size"] or 0)

        try:
            _move_path_to_recycle_bin(fp)
            deleted_ids.append(cid)
            deleted_paths.append(r["file_path"])
            freed_bytes += fsize
            if r["media_type"] == "video":
                video_deleted += 1
            else:
                photo_deleted += 1
            if r["thumb_path"]:
                thumbs_to_remove.append(r["thumb_path"])
        except Exception as e:
            errors.append(f"{r['filename']}: {e}")

    all_removed_ids = deleted_ids + missing_ids
    if all_removed_ids:
        with db_cursor() as (_, cur):
            cur.executemany("DELETE FROM curation_items WHERE id = ?", [(i,) for i in all_removed_ids])
            # Also remove from photos table so Face Gallery stays synced
            cur.executemany("DELETE FROM photos WHERE file_path = ?", [(p,) for p in deleted_paths])
            # Update source_folders counts
            for sf_id in affected_source_folders:
                p_cnt = cur.execute("SELECT COUNT(*) FROM photos WHERE source_folder_id = ?", (sf_id,)).fetchone()[0]
                f_cnt = cur.execute(
                    """
                    SELECT COUNT(*) FROM detected_faces df
                    JOIN photos p ON p.id = df.photo_id
                    WHERE p.source_folder_id = ?
                    """,
                    (sf_id,),
                ).fetchone()[0]
                cur.execute(
                    "UPDATE source_folders SET photo_count = ?, face_count = ? WHERE id = ?",
                    (p_cnt, f_cnt, sf_id),
                )

            if deleted_ids:
                prev_saved = 0
                try:
                    prev_saved = int(get_setting("curation_total_saved_bytes", "0") or "0")
                except ValueError:
                    prev_saved = 0
                new_saved = prev_saved + freed_bytes
                cur.execute(
                    "INSERT INTO settings (key, value) VALUES ('curation_total_saved_bytes', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(new_saved),),
                )
                cur.execute(
                    """
                    INSERT INTO curation_history (action_type, summary, destination_dir, total_files, total_bytes)
                    VALUES ('recycle_bin', ?, 'Recycle Bin Windows', ?, ?)
                    """,
                    (
                        f"Hapus manual ke Recycle Bin ({photo_deleted} foto, {video_deleted} video)",
                        len(deleted_ids),
                        freed_bytes,
                    ),
                )

        # Clean up thumbs safely if no remaining row references them
        for tname in thumbs_to_remove:
            try:
                p = THUMBS_DIR / tname
                if p.exists() and p.is_file():
                    p.unlink()
            except OSError:
                pass

    return {
        "deleted_count": len(deleted_ids),
        "missing_cleaned": len(missing_ids),
        "photo_deleted": photo_deleted,
        "video_deleted": video_deleted,
        "freed_bytes": freed_bytes,
        "errors": errors[:20],
        "stats": get_curation_stats(),
    }


# --- Curation Automatic & Manual Folder Sorter ---

def _effective_status_sql(alias: str = "c") -> str:
    return (
        f"CASE "
        f"WHEN {alias}.manual_status = 'keep' THEN 'good' "
        f"WHEN {alias}.manual_status = 'reject' THEN 'unusable' "
        f"ELSE {alias}.auto_status END"
    )


def _pick_primary_category_folder(eff_status: str, issues: List[str]) -> str:
    if eff_status == "good":
        return "Layak"
    prefix = "Tidak_Layak" if eff_status == "unusable" else "Perlu_Tinjau"
    priority = ["corrupt", "blur", "dark", "overexposed", "low_contrast", "duplicate", "low_res"]
    for key in priority:
        if key in issues:
            return os.path.join(prefix, ISSUE_FOLDER_NAMES[key])
    return os.path.join(prefix, "Ditandai_Manual")


def _build_curation_sort_plan(
    scope: str = "unusable",
    structure: str = "by_category",
    item_ids: Optional[List[int]] = None,
    source_folder_id: Optional[int] = None,
    media_type: str = "all",
    preserve_subfolders: bool = True,
) -> Dict[str, Any]:
    eff_expr = _effective_status_sql("c")
    where_clauses: List[str] = ["1=1"]
    params: List[Any] = []

    if scope == "selected":
        clean_ids = [int(x) for x in (item_ids or []) if int(x) > 0]
        if not clean_ids:
            return {"total_files": 0, "total_bytes": 0, "total_folders": 0, "breakdown": [], "items": []}
        placeholders = ",".join("?" for _ in clean_ids)
        where_clauses.append(f"c.id IN ({placeholders})")
        params.extend(clean_ids)
    elif scope == "unusable":
        where_clauses.append(f"({eff_expr}) = 'unusable'")
    elif scope == "review":
        where_clauses.append(f"({eff_expr}) = 'review'")
    elif scope == "flagged":
        where_clauses.append(f"({eff_expr}) IN ('unusable', 'review')")
    elif scope == "good":
        where_clauses.append(f"({eff_expr}) = 'good'")
    elif scope == "duplicates":
        where_clauses.append("c.dup_group_id IS NOT NULL AND c.is_dup_best = 0")
    elif scope == "all_categorized":
        pass
    else:
        where_clauses.append(f"({eff_expr}) = 'unusable'")

    if source_folder_id is not None:
        where_clauses.append("c.source_folder_id = ?")
        params.append(source_folder_id)

    if media_type in ("photo", "video"):
        where_clauses.append("c.media_type = ?")
        params.append(media_type)

    where_sql = " AND ".join(where_clauses)
    with db_cursor() as (_, cur):
        rows = cur.execute(
            f"""
            SELECT
                c.id, c.file_path, c.filename, c.parent_folder_name, c.media_type,
                c.file_size, c.issues_json, c.auto_status, c.manual_status,
                ({eff_expr}) AS effective_status
            FROM curation_items c
            WHERE {where_sql}
            ORDER BY effective_status ASC, c.parent_folder_name COLLATE NOCASE ASC, c.filename COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    groups_map: Dict[str, Dict[str, Any]] = {}
    items: List[Dict[str, Any]] = []
    unique_folders: Set[str] = set()
    total_bytes = 0

    for r in rows:
        eff = r["effective_status"]
        try:
            issues = json.loads(r["issues_json"] or "[]")
        except Exception:
            issues = []

        if structure == "quarantine":
            top_bucket = "_Karantina_Kurasi"
        elif structure == "by_status":
            top_bucket = {"good": "Layak", "review": "Perlu_Tinjau", "unusable": "Tidak_Layak"}.get(eff, "Lainnya")
        else:
            top_bucket = _pick_primary_category_folder(eff, issues)

        sub_folder = sanitize_folder_name(r["parent_folder_name"], "Sumber") if preserve_subfolders else ""
        rel_dir = os.path.join(top_bucket, sub_folder) if sub_folder else top_bucket
        unique_folders.add(rel_dir)

        fsize = int(r["file_size"] or 0)
        total_bytes += fsize

        items.append(
            {
                "id": int(r["id"]),
                "file_path": r["file_path"],
                "filename": r["filename"],
                "media_type": r["media_type"],
                "file_size": fsize,
                "top_bucket": top_bucket,
                "sub_folder": sub_folder,
                "rel_dir": rel_dir,
            }
        )

        g_entry = groups_map.setdefault(
            top_bucket,
            {"bucket": top_bucket, "file_count": 0, "total_bytes": 0, "subfolders": {}},
        )
        g_entry["file_count"] += 1
        g_entry["total_bytes"] += fsize
        if sub_folder:
            sf_map = g_entry["subfolders"].setdefault(sub_folder, {"count": 0, "bytes": 0})
            sf_map["count"] += 1
            sf_map["bytes"] += fsize

    breakdown = []
    for k in sorted(groups_map.keys()):
        g = groups_map[k]
        breakdown.append(
            {
                "bucket": g["bucket"],
                "file_count": g["file_count"],
                "total_bytes": g["total_bytes"],
                "subfolders": [
                    {"name": sk, "count": sv["count"], "bytes": sv["bytes"]}
                    for sk, sv in sorted(g["subfolders"].items(), key=lambda kv: kv[0].lower())
                ],
            }
        )

    return {
        "total_files": len(items),
        "total_bytes": total_bytes,
        "total_folders": len(unique_folders),
        "breakdown": breakdown,
        "items": items,
    }


def preview_curation_sort(
    scope: str = "unusable",
    structure: str = "by_category",
    item_ids: Optional[List[int]] = None,
    source_folder_id: Optional[int] = None,
    media_type: str = "all",
    preserve_subfolders: bool = True,
) -> Dict[str, Any]:
    plan = _build_curation_sort_plan(
        scope=scope,
        structure=structure,
        item_ids=item_ids,
        source_folder_id=source_folder_id,
        media_type=media_type,
        preserve_subfolders=preserve_subfolders,
    )
    return {
        "total_files": plan["total_files"],
        "total_bytes": plan["total_bytes"],
        "total_folders": plan["total_folders"],
        "breakdown": plan["breakdown"],
    }


class CurationSortManager:
    """Background worker to sort curated photos & videos into organized destination/quarantine folders."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "running": False,
            "phase": "idle",
            "message": "Siap menyortir file hasil kurasi.",
            "destination_dir": "",
            "mode": "copy",
            "total_files": 0,
            "processed_files": 0,
            "copied_count": 0,
            "skipped_existing": 0,
            "missing_source": 0,
            "failed_count": 0,
            "total_bytes": 0,
            "total_folders": 0,
            "current_file": "",
            "started_at": None,
            "finished_at": None,
            "elapsed_seconds": 0.0,
            "errors": [],
            "error": None,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            snap = dict(self._state)
            snap["errors"] = list(self._state.get("errors", []))
            if snap["running"] and snap["started_at"]:
                snap["elapsed_seconds"] = round(time.time() - snap["started_at"], 1)
            return snap

    def cancel(self) -> bool:
        with self._lock:
            if not self._state["running"]:
                return False
            self._cancel_event.set()
            self._state["message"] = "Menghentikan sortir kurasi..."
            return True

    def start_sort(
        self,
        destination_dir: str,
        scope: str = "unusable",
        structure: str = "by_category",
        mode: str = "copy",
        item_ids: Optional[List[int]] = None,
        source_folder_id: Optional[int] = None,
        media_type: str = "all",
        preserve_subfolders: bool = True,
    ) -> Dict[str, Any]:
        if not destination_dir or not destination_dir.strip():
            raise ValueError("Folder tujuan sortir kurasi belum diisi.")
        clean_mode = (mode or "copy").lower().strip()
        if clean_mode not in ("copy", "move"):
            raise ValueError("Mode file harus 'copy' atau 'move'.")

        dest_root = Path(destination_dir.strip())
        dest_root.mkdir(parents=True, exist_ok=True)
        set_setting("curation_last_export_dir", str(dest_root))

        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Sortir kurasi sedang berjalan. Tunggu selesai atau hentikan terlebih dahulu.")

            self._cancel_event.clear()
            self._state.update(
                {
                    "running": True,
                    "phase": "preparing",
                    "message": "Menyiapkan daftar file hasil kurasi...",
                    "destination_dir": str(dest_root),
                    "mode": clean_mode,
                    "total_files": 0,
                    "processed_files": 0,
                    "copied_count": 0,
                    "skipped_existing": 0,
                    "missing_source": 0,
                    "failed_count": 0,
                    "total_bytes": 0,
                    "total_folders": 0,
                    "current_file": "",
                    "started_at": time.time(),
                    "finished_at": None,
                    "elapsed_seconds": 0.0,
                    "errors": [],
                    "error": None,
                }
            )
            self._thread = threading.Thread(
                target=self._run,
                args=(dest_root, scope, structure, clean_mode, item_ids, source_folder_id, media_type, preserve_subfolders),
                daemon=True,
                name="CurationSortWorker",
            )
            self._thread.start()
            return self.get_status()

    def _run(
        self,
        dest_root: Path,
        scope: str,
        structure: str,
        mode: str,
        item_ids: Optional[List[int]],
        source_folder_id: Optional[int],
        media_type: str,
        preserve_subfolders: bool,
    ) -> None:
        try:
            plan = _build_curation_sort_plan(
                scope=scope,
                structure=structure,
                item_ids=item_ids,
                source_folder_id=source_folder_id,
                media_type=media_type,
                preserve_subfolders=preserve_subfolders,
            )
            items = plan["items"]
            action_word = "memindahkan" if mode == "move" else "menyalin"
            done_word = "dipindahkan" if mode == "move" else "disalin"

            if not items:
                with self._lock:
                    now = time.time()
                    self._state.update(
                        {
                            "running": False,
                            "phase": "done",
                            "message": "Tidak ada file sesuai kriteria untuk disortir.",
                            "finished_at": now,
                            "elapsed_seconds": round(now - (self._state["started_at"] or now), 1),
                        }
                    )
                return

            with self._lock:
                self._state.update(
                    {
                        "phase": "sorting",
                        "total_files": len(items),
                        "total_bytes": plan["total_bytes"],
                        "message": f"Sedang {action_word} {len(items)} file...",
                    }
                )

            copied_count = 0
            skipped_existing = 0
            missing_source = 0
            failed_count = 0
            moved_bytes = 0
            errors: List[str] = []
            created_folders: Set[str] = set()
            moved_item_ids: List[int] = []
            moved_old_paths: List[str] = []

            for idx, item in enumerate(items, start=1):
                if self._cancel_event.is_set():
                    break

                label_rel = f"{item['rel_dir']} \\ {item['filename']}"
                with self._lock:
                    self._state["current_file"] = label_rel

                src = Path(item["file_path"])
                if not src.exists():
                    missing_source += 1
                else:
                    target_dir = dest_root / item["rel_dir"]
                    target_dir.mkdir(parents=True, exist_ok=True)
                    created_folders.add(str(target_dir))
                    target_file = _resolve_unique_dest_path(target_dir, item["filename"], src)
                    try:
                        if target_file.exists():
                            skipped_existing += 1
                            if mode == "move" and src.resolve() != target_file.resolve():
                                src.unlink(missing_ok=True)
                                moved_item_ids.append(item["id"])
                                moved_old_paths.append(item["file_path"])
                                moved_bytes += int(item["file_size"] or 0)
                        else:
                            if mode == "move":
                                shutil.move(str(src), str(target_file))
                                moved_item_ids.append(item["id"])
                                moved_old_paths.append(item["file_path"])
                            else:
                                shutil.copy2(str(src), str(target_file))
                            copied_count += 1
                            moved_bytes += int(item["file_size"] or 0)
                    except Exception as e:
                        failed_count += 1
                        if len(errors) < 20:
                            errors.append(f"{item['filename']}: {e}")

                with self._lock:
                    self._state["processed_files"] = idx
                    self._state["copied_count"] = copied_count
                    self._state["skipped_existing"] = skipped_existing
                    self._state["missing_source"] = missing_source
                    self._state["failed_count"] = failed_count
                    self._state["total_folders"] = len(created_folders)
                    self._state["errors"] = list(errors)

            # Sync DB if files were moved out of source folders
            if moved_item_ids:
                with db_cursor() as (_, cur):
                    cur.executemany("DELETE FROM curation_items WHERE id = ?", [(i,) for i in moved_item_ids])
                    cur.executemany("DELETE FROM photos WHERE file_path = ?", [(p,) for p in moved_old_paths])

            if copied_count + skipped_existing > 0:
                with db_cursor() as (_, cur):
                    cur.execute(
                        """
                        INSERT INTO curation_history (action_type, summary, destination_dir, total_files, total_bytes)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            f"sort_{mode}",
                            f"Sortir kurasi ({scope} · {mode.upper()}) ke {len(created_folders)} folder",
                            str(dest_root),
                            copied_count + skipped_existing,
                            moved_bytes,
                        ),
                    )

            cancelled = self._cancel_event.is_set()
            with self._lock:
                now = time.time()
                elapsed = round(now - (self._state["started_at"] or now), 1)
                if cancelled:
                    msg = f"Sortir kurasi dihentikan. {copied_count} file sempat {done_word}."
                    phase = "cancelled"
                else:
                    msg = f"{copied_count} file berhasil {done_word} ke {len(created_folders)} folder"
                    if skipped_existing:
                        msg += f" ({skipped_existing} sudah ada)"
                    if missing_source:
                        msg += f" · {missing_source} tidak ditemukan"
                    msg += f". Lokasi: {dest_root}"
                    phase = "done"

                self._state.update(
                    {
                        "running": False,
                        "phase": phase,
                        "message": msg,
                        "current_file": "",
                        "finished_at": now,
                        "elapsed_seconds": elapsed,
                        "total_folders": len(created_folders),
                        "errors": errors,
                    }
                )
        except Exception as e:
            with self._lock:
                now = time.time()
                self._state.update(
                    {
                        "running": False,
                        "phase": "error",
                        "error": str(e),
                        "message": f"Gagal menyortir kurasi: {e}",
                        "finished_at": now,
                        "elapsed_seconds": round(now - (self._state["started_at"] or now), 1),
                    }
                )


curation_analyzer = CurationAnalyzer()
curation_sort_manager = CurationSortManager()
