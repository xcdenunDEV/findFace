import hashlib
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import IMAGE_EXTENSIONS, THUMBS_DIR
from .database import (
    db_cursor,
    embedding_to_blob,
    extract_main_folder_name,
    get_similarity_threshold,
    set_setting,
)
from .face_engine import (
    build_reference_index,
    face_engine,
    load_image_bgr,
    match_embedding_against_index,
    save_thumbnail,
)


def _iter_image_files(root_dir: Path) -> List[Path]:
    files: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        # Skip hidden / system / recycle bin directories
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".") and d.lower() not in {"$recycle.bin", "system volume information", "__pycache__"}
        ]
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext in IMAGE_EXTENSIONS:
                files.append(Path(dirpath) / fname)
    files.sort()
    return files


def _make_thumb_filename(file_path: str, mtime: float) -> str:
    h = hashlib.md5(f"{file_path}|{mtime}".encode("utf-8", errors="ignore")).hexdigest()
    return f"{h}.jpg"


def _bbox_iou(a: tuple, b: tuple) -> float:
    """Compute Intersection-over-Union between two normalized (x, y, w, h) boxes."""
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0.0 else 0.0


class ScanManager:
    """Background folder scanner with live progress, incremental skip, and cancel support."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "running": False,
            "phase": "idle",  # idle | loading_models | indexing | scanning | done | cancelled | error
            "message": "Siap memindai folder foto.",
            "folder_id": None,
            "folder_path": "",
            "total_files": 0,
            "processed_files": 0,
            "skipped_files": 0,
            "new_scanned_files": 0,
            "failed_files": 0,
            "failed_file_list": [],
            "preserved_manual_tags": 0,
            "stale_warning": "",
            "faces_found": 0,
            "matched_faces": 0,
            "current_file": "",
            "started_at": None,
            "finished_at": None,
            "elapsed_seconds": 0.0,
            "error": None,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            snap = dict(self._state)
            snap["failed_file_list"] = list(self._state.get("failed_file_list", []))
            if snap["running"] and snap["started_at"]:
                snap["elapsed_seconds"] = round(time.time() - snap["started_at"], 1)
            return snap

    def cancel(self) -> bool:
        with self._lock:
            if not self._state["running"]:
                return False
            self._cancel_event.set()
            self._state["message"] = "Menghentikan pemindaian..."
            return True

    def start_scan(self, folder_id: Optional[int] = None, force_rescan: bool = False) -> Dict[str, Any]:
        with self._lock:
            if self._state["running"]:
                raise RuntimeError("Pemindaian sedang berjalan. Tunggu selesai atau hentikan terlebih dahulu.")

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
                raise ValueError("Belum ada folder sumber foto yang ditambahkan.")

            self._cancel_event.clear()
            self._state.update(
                {
                    "running": True,
                    "phase": "loading_models",
                    "message": "Memuat model AI pengenalan wajah lokal...",
                    "folder_id": folder_id,
                    "folder_path": folders[0]["path"] if len(folders) == 1 else f"{len(folders)} folder sumber",
                    "total_files": 0,
                    "processed_files": 0,
                    "skipped_files": 0,
                    "new_scanned_files": 0,
                    "failed_files": 0,
                    "failed_file_list": [],
                    "preserved_manual_tags": 0,
                    "stale_warning": "",
                    "faces_found": 0,
                    "matched_faces": 0,
                    "current_file": "",
                    "started_at": time.time(),
                    "finished_at": None,
                    "elapsed_seconds": 0.0,
                    "error": None,
                }
            )

            self._thread = threading.Thread(
                target=self._run_scan,
                args=(folders, force_rescan),
                daemon=True,
                name="FindFaceScanner",
            )
            self._thread.start()
            return self.get_status()

    def _run_scan(self, folders: List[Dict[str, Any]], force_rescan: bool) -> None:
        try:
            # Step 1: Ensure AI models are loaded
            face_engine.ensure_models()

            with self._lock:
                self._state["phase"] = "indexing"
                self._state["message"] = "Mengumpulkan daftar file foto..."

            # Step 2: Gather all image files across target source folders
            folder_files: List[tuple] = []  # (folder_dict, [Path, ...])
            total_files = 0
            for f in folders:
                root = Path(f["path"])
                if not root.exists() or not root.is_dir():
                    continue
                imgs = _iter_image_files(root)
                folder_files.append((f, imgs))
                total_files += len(imgs)

            with self._lock:
                self._state["total_files"] = total_files
                self._state["phase"] = "scanning"
                self._state["message"] = f"Memindai {total_files} foto..."

            # Build reference index once for real-time matching while scanning
            threshold = get_similarity_threshold()
            ref_pids, ref_matrix = build_reference_index()

            for folder_info, files in folder_files:
                fid = int(folder_info["id"])
                root_path = Path(folder_info["path"]).resolve()

                # Load existing photos in this source folder for incremental skip
                with db_cursor() as (_, cur):
                    existing_rows = cur.execute(
                        "SELECT id, file_path, file_size, file_mtime, thumb_path FROM photos WHERE source_folder_id = ?",
                        (fid,),
                    ).fetchall()
                existing_map = {
                    os.path.normcase(r["file_path"]): dict(r) for r in existing_rows
                }
                seen_norm_paths = set()

                for img_path in files:
                    if self._cancel_event.is_set():
                        break

                    abs_str = str(img_path.resolve())
                    norm_str = os.path.normcase(abs_str)
                    seen_norm_paths.add(norm_str)

                    with self._lock:
                        self._state["current_file"] = f"{img_path.parent.name}\\{img_path.name}"

                    try:
                        stat = img_path.stat()
                        f_size = stat.st_size
                        f_mtime = stat.st_mtime
                    except OSError as os_err:
                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["failed_files"] += 1
                            if len(self._state["failed_file_list"]) < 50:
                                self._state["failed_file_list"].append(
                                    {"file": f"{img_path.parent.name}\\{img_path.name}", "reason": str(os_err)}
                                )
                        continue

                    existing = existing_map.get(norm_str)
                    if (
                        existing
                        and not force_rescan
                        and existing["file_size"] == f_size
                        and abs(float(existing["file_mtime"]) - f_mtime) < 1.0
                        and existing["thumb_path"]
                        and (THUMBS_DIR / existing["thumb_path"]).exists()
                    ):
                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["skipped_files"] += 1
                        continue

                    # Process image: load, generate thumbnail, detect & embed faces
                    try:
                        bgr, width, height = load_image_bgr(img_path)
                        thumb_name = _make_thumb_filename(abs_str, f_mtime)
                        thumb_dest = THUMBS_DIR / thumb_name
                        if not thumb_dest.exists():
                            save_thumbnail(bgr, thumb_dest)

                        detected = face_engine.detect_and_embed(bgr)

                        parent_folder_name, rel_parent = extract_main_folder_name(img_path, root_path)

                        # Save photo & faces atomically in DB
                        photo_matched = 0
                        with db_cursor() as (_, cur):
                            cur.execute(
                                """
                                INSERT INTO photos (
                                    source_folder_id, file_path, filename, parent_folder_name,
                                    relative_folder, file_size, file_mtime, width, height,
                                    thumb_path, face_count, scanned_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                                ON CONFLICT(file_path) DO UPDATE SET
                                    source_folder_id = excluded.source_folder_id,
                                    filename = excluded.filename,
                                    parent_folder_name = excluded.parent_folder_name,
                                    relative_folder = excluded.relative_folder,
                                    file_size = excluded.file_size,
                                    file_mtime = excluded.file_mtime,
                                    width = excluded.width,
                                    height = excluded.height,
                                    thumb_path = excluded.thumb_path,
                                    face_count = excluded.face_count,
                                    scanned_at = CURRENT_TIMESTAMP
                                """,
                                (
                                    fid,
                                    abs_str,
                                    img_path.name,
                                    parent_folder_name,
                                    rel_parent,
                                    f_size,
                                    f_mtime,
                                    width,
                                    height,
                                    thumb_name,
                                    len(detected),
                                ),
                            )
                            photo_row = cur.execute(
                                "SELECT id FROM photos WHERE file_path = ?", (abs_str,)
                            ).fetchone()
                            photo_id = int(photo_row["id"])

                            # Snapshot existing manual tags & rejected matches BEFORE deleting faces
                            old_faces_rows = cur.execute(
                                """
                                SELECT id, bbox_x, bbox_y, bbox_w, bbox_h, manual_person_id
                                FROM detected_faces
                                WHERE photo_id = ?
                                """,
                                (photo_id,),
                            ).fetchall()
                            preserved_annotations = []
                            for of in old_faces_rows:
                                old_fid = int(of["id"])
                                rej_pids = {
                                    int(r[0])
                                    for r in cur.execute(
                                        "SELECT person_id FROM rejected_matches WHERE face_id = ?",
                                        (old_fid,),
                                    ).fetchall()
                                }
                                if of["manual_person_id"] is not None or rej_pids:
                                    preserved_annotations.append(
                                        {
                                            "bbox": (
                                                float(of["bbox_x"]),
                                                float(of["bbox_y"]),
                                                float(of["bbox_w"]),
                                                float(of["bbox_h"]),
                                            ),
                                            "manual_person_id": int(of["manual_person_id"])
                                            if of["manual_person_id"] is not None
                                            else None,
                                            "rejected": rej_pids,
                                            "used": False,
                                        }
                                    )

                            # Replace previously detected faces for this photo on rescan
                            cur.execute("DELETE FROM detected_faces WHERE photo_id = ?", (photo_id,))

                            restored_in_photo = 0
                            for face in detected:
                                emb = face["embedding"]
                                blob, dim = embedding_to_blob(emb)
                                nx, ny, nw, nh = face["bbox_norm"]
                                new_bbox = (nx, ny, nw, nh)

                                # Match against preserved manual/rejected annotations via bbox IoU >= 0.40
                                best_ann = None
                                best_iou = 0.0
                                for ann in preserved_annotations:
                                    if ann["used"]:
                                        continue
                                    iou = _bbox_iou(ann["bbox"], new_bbox)
                                    if iou >= 0.40 and iou > best_iou:
                                        best_iou = iou
                                        best_ann = ann

                                manual_pid = None
                                rej_set = None
                                if best_ann is not None:
                                    best_ann["used"] = True
                                    manual_pid = best_ann["manual_person_id"]
                                    rej_set = best_ann["rejected"] or None

                                if manual_pid is not None:
                                    matched_pid = manual_pid
                                    sim = 1.0
                                    restored_in_photo += 1
                                else:
                                    matched_pid, sim = match_embedding_against_index(
                                        emb,
                                        ref_pids,
                                        ref_matrix,
                                        threshold,
                                        rejected_person_ids=rej_set,
                                    )

                                if matched_pid is not None:
                                    photo_matched += 1
                                cur.execute(
                                    """
                                    INSERT INTO detected_faces (
                                        photo_id, bbox_x, bbox_y, bbox_w, bbox_h,
                                        det_score, embedding, embedding_dim,
                                        matched_person_id, similarity, manual_person_id
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        photo_id,
                                        nx,
                                        ny,
                                        nw,
                                        nh,
                                        float(face["score"]),
                                        blob,
                                        dim,
                                        matched_pid,
                                        float(sim),
                                        manual_pid,
                                    ),
                                )
                                new_face_id = int(cur.lastrowid)
                                if rej_set:
                                    cur.executemany(
                                        "INSERT OR IGNORE INTO rejected_matches (face_id, person_id) VALUES (?, ?)",
                                        [(new_face_id, rpid) for rpid in rej_set],
                                    )

                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["new_scanned_files"] += 1
                            self._state["faces_found"] += len(detected)
                            self._state["matched_faces"] += photo_matched
                            self._state["preserved_manual_tags"] += restored_in_photo

                    except Exception as img_err:
                        with self._lock:
                            self._state["processed_files"] += 1
                            self._state["failed_files"] += 1
                            if len(self._state["failed_file_list"]) < 50:
                                self._state["failed_file_list"].append(
                                    {"file": f"{img_path.parent.name}\\{img_path.name}", "reason": str(img_err)}
                                )

                # Clean up deleted files from DB if scan completed for this folder without cancellation
                if not self._cancel_event.is_set():
                    stale_ids = [
                        info["id"]
                        for norm_p, info in existing_map.items()
                        if norm_p not in seen_norm_paths
                    ]
                    existing_count = len(existing_map)
                    # Anti-wipe guard for Google Drive Desktop / removable drives:
                    # If >20% of previously indexed photos suddenly vanish (or 0 files seen), preserve DB safely!
                    should_block_wipe = (
                        existing_count >= 10
                        and stale_ids
                        and (len(seen_norm_paths) == 0 or (len(stale_ids) / float(existing_count)) > 0.20)
                    )
                    if should_block_wipe:
                        warn_msg = (
                            f"Pengaman aktif: {len(stale_ids)} dari {existing_count} foto di \"{folder_info['name']}\" "
                            f"tidak terbaca (kemungkinan Google Drive belum tersinkron penuh). Indeks lama tetap dipertahankan aman."
                        )
                        print(f"[Scanner] {warn_msg}")
                        with self._lock:
                            self._state["stale_warning"] = warn_msg

                    with db_cursor() as (_, cur):
                        if stale_ids and not should_block_wipe:
                            cur.executemany(
                                "DELETE FROM photos WHERE id = ?",
                                [(pid,) for pid in stale_ids],
                            )
                        p_cnt = cur.execute(
                            "SELECT COUNT(*) FROM photos WHERE source_folder_id = ?", (fid,)
                        ).fetchone()[0]
                        f_cnt = cur.execute(
                            """
                            SELECT COUNT(*) FROM detected_faces df
                            JOIN photos p ON p.id = df.photo_id
                            WHERE p.source_folder_id = ?
                            """,
                            (fid,),
                        ).fetchone()[0]
                        cur.execute(
                            """
                            UPDATE source_folders
                            SET last_scanned_at = ?, photo_count = ?, face_count = ?
                            WHERE id = ?
                            """,
                            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), p_cnt, f_cnt, fid),
                        )

                if self._cancel_event.is_set():
                    break

            with self._lock:
                elapsed = round(time.time() - (self._state["started_at"] or time.time()), 1)
                self._state["running"] = False
                self._state["finished_at"] = time.time()
                self._state["elapsed_seconds"] = elapsed
                self._state["current_file"] = ""
                if self._cancel_event.is_set():
                    self._state["phase"] = "cancelled"
                    self._state["message"] = (
                        f"Pemindaian dihentikan ({self._state['processed_files']}/{self._state['total_files']} foto)."
                    )
                else:
                    if force_rescan or self._state["new_scanned_files"] > 0:
                        if force_rescan and self._state["folder_id"] is None:
                            set_setting("indexed_engine_profile", face_engine.profile_id)
                        elif not self._state["skipped_files"] and self._state["new_scanned_files"] > 0:
                            set_setting("indexed_engine_profile", face_engine.profile_id)
                    self._state["phase"] = "done"
                    self._state["message"] = (
                        f"Selesai! {self._state['new_scanned_files']} foto baru dipindai, "
                        f"{self._state['skipped_files']} dilewati (sudah ada), "
                        f"{self._state['faces_found']} wajah terdeteksi."
                    )

        except Exception as e:
            with self._lock:
                elapsed = round(time.time() - (self._state["started_at"] or time.time()), 1)
                self._state["running"] = False
                self._state["phase"] = "error"
                self._state["error"] = str(e)
                self._state["elapsed_seconds"] = elapsed
                self._state["message"] = f"Terjadi kesalahan saat memindai: {e}"


scan_manager = ScanManager()
