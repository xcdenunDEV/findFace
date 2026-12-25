import io
import os
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from .config import (
    ARCFACE_MODEL_PATH,
    BUFFALO_S_URL,
    DETECTION_MAX_SIDE,
    DETECTION_NMS_THRESHOLD,
    DETECTION_SCORE_THRESHOLD,
    FACE_CROP_SIZE,
    SFACE_MODEL_PATH,
    SFACE_MODEL_URL,
    THUMB_MAX_SIZE,
    YUNET_MODEL_PATH,
    YUNET_MODEL_URL,
)
from .database import (
    blob_to_embedding,
    db_cursor,
    get_setting,
    get_similarity_threshold,
    set_setting,
)

# Standard 5-point ArcFace alignment template (112x112)
# Order matches YuNet output: right_eye (viewer left), left_eye (viewer right),
# nose_tip, right_mouth (viewer left), left_mouth (viewer right)
ARCFACE_TEMPLATE_112 = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


def load_image_bgr(path_or_bytes: Any) -> Tuple[np.ndarray, int, int]:
    """Load an image safely with EXIF orientation correction and Unicode Windows path support.
    Returns (bgr_ndarray, width, height).
    """
    if isinstance(path_or_bytes, (str, Path)):
        with Image.open(path_or_bytes) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            rgb = np.array(img)
    elif isinstance(path_or_bytes, (bytes, bytearray)):
        with Image.open(io.BytesIO(path_or_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            rgb = np.array(img)
    else:
        raise ValueError("Unsupported image input type")

    h, w = rgb.shape[:2]
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return bgr, w, h


def save_thumbnail(bgr: np.ndarray, dest_path: Path) -> None:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(rgb)
    img.thumbnail(THUMB_MAX_SIZE, Image.Resampling.LANCZOS)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest_path), format="JPEG", quality=82, optimize=True)


def save_face_crop(
    bgr: np.ndarray,
    bbox_px: Tuple[float, float, float, float],
    dest_path: Path,
    margin: float = 0.35,
) -> None:
    h, w = bgr.shape[:2]
    x, y, bw, bh = bbox_px
    side = max(bw, bh)
    cx = x + bw / 2.0
    cy = y + bh / 2.0
    half = side * (0.5 + margin)

    x1 = max(0, int(round(cx - half)))
    y1 = max(0, int(round(cy - half)))
    x2 = min(w, int(round(cx + half)))
    y2 = min(h, int(round(cy + half)))

    if x2 <= x1 or y2 <= y1:
        x1, y1, x2, y2 = 0, 0, w, h

    crop_rgb = cv2.cvtColor(bgr[y1:y2, x1:x2], cv2.COLOR_BGR2RGB)
    img = Image.fromarray(crop_rgb)
    img = ImageOps.fit(img, FACE_CROP_SIZE, method=Image.Resampling.LANCZOS)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest_path), format="JPEG", quality=88, optimize=True)


def align_face_112(bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray:
    """Warp face to standard 112x112 ArcFace alignment using 5 YuNet landmarks."""
    landmarks = np.array(
        [
            [face_row[4], face_row[5]],
            [face_row[6], face_row[7]],
            [face_row[8], face_row[9]],
            [face_row[10], face_row[11]],
            [face_row[12], face_row[13]],
        ],
        dtype=np.float32,
    )
    M, _ = cv2.estimateAffinePartial2D(landmarks, ARCFACE_TEMPLATE_112, method=cv2.LMEDS)
    if M is None:
        # Fallback to bounding box crop if affine estimation fails
        h, w = bgr.shape[:2]
        x, y, bw, bh = face_row[0:4]
        x1, y1 = max(0, int(x)), max(0, int(y))
        x2, y2 = min(w, int(x + bw)), min(h, int(y + bh))
        crop = bgr[y1:y2, x1:x2]
        if crop.size == 0:
            return cv2.resize(bgr, (112, 112))
        return cv2.resize(crop, (112, 112))

    return cv2.warpAffine(
        bgr,
        M,
        (112, 112),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )


def _download_file(url: str, dest: Path, label: str = "") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "FindFaceLocal/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp_path, "wb") as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp_path, dest)


class FaceEngine:
    """Thread-safe local face detection & recognition engine (100% offline once models are cached)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._detector = None
        self._ort_session = None
        self._ort_input_name = None
        self._sface = None
        self._recognizer_backend: str = "uninitialized"
        self._embedding_dim: int = 0
        self._ready = False
        self._init_error: Optional[str] = None
        self._status_message: str = "Menunggu inisialisasi model..."

    @property
    def status(self) -> Dict[str, Any]:
        return {
            "ready": self._ready,
            "backend": self._recognizer_backend,
            "embedding_dim": self._embedding_dim,
            "message": self._status_message,
            "error": self._init_error,
        }

    def ensure_models(self, prefer_arcface: bool = True) -> None:
        with self._lock:
            if self._ready:
                return

            try:
                self._init_error = None
                # 1. Ensure YuNet face detector
                if not YUNET_MODEL_PATH.exists() or YUNET_MODEL_PATH.stat().st_size < 100_000:
                    self._status_message = "Mengunduh model deteksi wajah YuNet (~230 KB)..."
                    _download_file(YUNET_MODEL_URL, YUNET_MODEL_PATH, "YuNet")

                self._detector = cv2.FaceDetectorYN.create(
                    str(YUNET_MODEL_PATH),
                    "",
                    (320, 320),
                    DETECTION_SCORE_THRESHOLD,
                    DETECTION_NMS_THRESHOLD,
                    5000,
                )

                # 2. Ensure Recognizer: prefer InsightFace ArcFace (w600k_mbf.onnx) via ONNXRuntime
                #    because it excels at multi-ethnicity / Asian faces & varying angles/lighting.
                #    Fall back automatically to OpenCV SFace if ArcFace / ONNXRuntime isn't available.
                saved_model = get_setting("recognizer_model", "")
                use_arcface = prefer_arcface and saved_model != "sface"

                if use_arcface:
                    try:
                        import onnxruntime as ort

                        if not ARCFACE_MODEL_PATH.exists() or ARCFACE_MODEL_PATH.stat().st_size < 5_000_000:
                            self._status_message = "Mengunduh model pengenalan wajah ArcFace (buffalo_s)..."
                            zip_path = ARCFACE_MODEL_PATH.parent / "buffalo_s.zip"
                            _download_file(BUFFALO_S_URL, zip_path, "buffalo_s")
                            with zipfile.ZipFile(zip_path, "r") as zf:
                                target_member = None
                                for name in zf.namelist():
                                    if name.endswith("w600k_mbf.onnx"):
                                        target_member = name
                                        break
                                if not target_member:
                                    raise RuntimeError("w600k_mbf.onnx tidak ditemukan dalam arsip buffalo_s.zip")
                                with zf.open(target_member) as src, open(ARCFACE_MODEL_PATH, "wb") as dst:
                                    dst.write(src.read())
                            try:
                                zip_path.unlink(missing_ok=True)
                            except OSError:
                                pass

                        sess_opts = ort.SessionOptions()
                        sess_opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
                        sess_opts.inter_op_num_threads = 1
                        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

                        self._ort_session = ort.InferenceSession(
                            str(ARCFACE_MODEL_PATH),
                            sess_options=sess_opts,
                            providers=["CPUExecutionProvider"],
                        )
                        self._ort_input_name = self._ort_session.get_inputs()[0].name
                        # Warmup & verify dimension on this CPU
                        dummy = np.zeros((1, 3, 112, 112), dtype=np.float32)
                        out = self._ort_session.run(None, {self._ort_input_name: dummy})[0]
                        self._embedding_dim = int(out.reshape(-1).shape[0])
                        self._recognizer_backend = "arcface_w600k_mbf"
                        if not saved_model:
                            set_setting("recognizer_model", "arcface_w600k_mbf")
                    except Exception as arc_err:
                        # Fall back to SFace cleanly
                        self._ort_session = None
                        self._status_message = f"ArcFace fallback ke SFace ({arc_err})..."
                        self._init_sface()
                else:
                    self._init_sface()

                self._ready = True
                self._status_message = f"Siap ({self._recognizer_backend}, {self._embedding_dim}D)"
            except Exception as e:
                self._init_error = str(e)
                self._status_message = f"Gagal memuat model: {e}"
                raise

    def _init_sface(self) -> None:
        if not SFACE_MODEL_PATH.exists() or SFACE_MODEL_PATH.stat().st_size < 10_000_000:
            self._status_message = "Mengunduh model pengenalan wajah SFace (~38 MB)..."
            _download_file(SFACE_MODEL_URL, SFACE_MODEL_PATH, "SFace")
        self._sface = cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")
        self._embedding_dim = 128
        self._recognizer_backend = "sface"
        set_setting("recognizer_model", "sface")

    def _extract_embedding_locked(self, bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray:
        if self._ort_session is not None:
            aligned = align_face_112(bgr, face_row)
            blob = cv2.dnn.blobFromImage(
                aligned,
                1.0 / 127.5,
                (112, 112),
                (127.5, 127.5, 127.5),
                swapRB=True,
            )
            feat = self._ort_session.run(None, {self._ort_input_name: blob})[0].reshape(-1).astype(np.float32)
        elif self._sface is not None:
            aligned = self._sface.alignCrop(bgr, face_row)
            feat = self._sface.feature(aligned).reshape(-1).astype(np.float32)
        else:
            raise RuntimeError("Face recognizer belum diinisialisasi")

        norm = float(np.linalg.norm(feat))
        if norm > 0:
            feat = feat / norm
        return feat

    def detect_and_embed(
        self,
        bgr: np.ndarray,
        max_side: int = DETECTION_MAX_SIDE,
        score_threshold: float = DETECTION_SCORE_THRESHOLD,
        min_face_px: int = 24,
    ) -> List[Dict[str, Any]]:
        """Detect all faces in BGR image and compute L2-normalized embeddings.
        Returns list of dicts with:
          - bbox_px: (x, y, w, h) in original image coordinates
          - bbox_norm: (nx, ny, nw, nh) in [0, 1]
          - score: float detection confidence
          - embedding: np.ndarray (float32, L2-normalized)
        """
        self.ensure_models()
        orig_h, orig_w = bgr.shape[:2]
        scale = 1.0
        if max(orig_h, orig_w) > max_side:
            scale = max_side / float(max(orig_h, orig_w))
            det_w = max(32, int(round(orig_w * scale)))
            det_h = max(32, int(round(orig_h * scale)))
            det_img = cv2.resize(bgr, (det_w, det_h), interpolation=cv2.INTER_AREA)
        else:
            det_w, det_h = orig_w, orig_h
            det_img = bgr

        with self._lock:
            self._detector.setScoreThreshold(score_threshold)
            self._detector.setInputSize((det_w, det_h))
            _, raw_faces = self._detector.detect(det_img)

            if raw_faces is None or len(raw_faces) == 0:
                return []

            results: List[Dict[str, Any]] = []
            inv_scale = 1.0 / scale

            for row in raw_faces:
                det_score = float(row[14])
                x, y, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                if bw < min_face_px * scale or bh < min_face_px * scale:
                    continue

                # Scale row back to original image coordinates for sharp alignment crop
                orig_row = row.copy()
                orig_row[0:14] = orig_row[0:14] * inv_scale

                ox = max(0.0, float(orig_row[0]))
                oy = max(0.0, float(orig_row[1]))
                obw = max(1.0, min(float(orig_row[2]), orig_w - ox))
                obh = max(1.0, min(float(orig_row[3]), orig_h - oy))

                emb = self._extract_embedding_locked(bgr, orig_row)
                results.append(
                    {
                        "bbox_px": (ox, oy, obw, obh),
                        "bbox_norm": (
                            ox / float(orig_w),
                            oy / float(orig_h),
                            obw / float(orig_w),
                            obh / float(orig_h),
                        ),
                        "score": det_score,
                        "embedding": emb,
                    }
                )

            # Sort largest / highest confidence first
            results.sort(key=lambda f: (f["bbox_px"][2] * f["bbox_px"][3]), reverse=True)
            return results

    def extract_primary_reference_face(
        self, bgr: np.ndarray
    ) -> Tuple[Optional[Dict[str, Any]], int]:
        """For reference photos (1-5 per person): detect faces and pick the most prominent clear face.
        Uses a slightly more permissive threshold first so studio/selfie/portrait shots succeed reliably.
        Returns (best_face_dict_or_None, total_faces_detected).
        """
        faces = self.detect_and_embed(bgr, max_side=1280, score_threshold=0.55, min_face_px=30)
        if not faces:
            return None, 0
        # Prefer largest face (typically the subject in a reference portrait)
        return faces[0], len(faces)


def build_reference_index() -> Tuple[List[int], Optional[np.ndarray]]:
    """Build a vectorized reference embedding index for fast NumPy matching.
    For each person, includes all 1..5 individual reference embeddings PLUS their L2-normalized centroid.
    Returns (person_ids_per_row, matrix_NxD).
    """
    with db_cursor() as (_, cur):
        rows = cur.execute(
            "SELECT person_id, embedding, embedding_dim FROM person_references ORDER BY person_id, id"
        ).fetchall()

    if not rows:
        return [], None

    grouped: Dict[int, List[np.ndarray]] = {}
    target_dim = None
    for row in rows:
        dim = int(row["embedding_dim"])
        if target_dim is None:
            target_dim = dim
        if dim != target_dim:
            continue
        emb = blob_to_embedding(row["embedding"], dim)
        grouped.setdefault(int(row["person_id"]), []).append(emb)

    if not grouped:
        return [], None

    person_ids: List[int] = []
    vectors: List[np.ndarray] = []

    for pid, embs in grouped.items():
        for e in embs:
            person_ids.append(pid)
            vectors.append(e)
        if len(embs) > 1:
            centroid = np.mean(np.stack(embs, axis=0), axis=0)
            norm = float(np.linalg.norm(centroid))
            if norm > 0:
                centroid = centroid / norm
            person_ids.append(pid)
            vectors.append(centroid)

    matrix = np.stack(vectors, axis=0).astype(np.float32)
    return person_ids, matrix


def match_embedding_against_index(
    emb: np.ndarray,
    ref_person_ids: List[int],
    ref_matrix: Optional[np.ndarray],
    threshold: float,
    rejected_person_ids: Optional[set] = None,
) -> Tuple[Optional[int], float]:
    if ref_matrix is None or len(ref_person_ids) == 0:
        return None, 0.0
    if emb.shape[0] != ref_matrix.shape[1]:
        return None, 0.0

    sims = ref_matrix @ emb  # cosine similarity since both are L2-normalized
    # Aggregate max score per person
    best_per_person: Dict[int, float] = {}
    for pid, sim in zip(ref_person_ids, sims.tolist()):
        if rejected_person_ids and pid in rejected_person_ids:
            continue
        prev = best_per_person.get(pid)
        if prev is None or sim > prev:
            best_per_person[pid] = sim

    if not best_per_person:
        return None, 0.0

    best_pid, best_sim = max(best_per_person.items(), key=lambda kv: kv[1])
    if best_sim >= threshold:
        return best_pid, float(best_sim)
    return None, float(best_sim)


def recompute_all_matches(threshold: Optional[float] = None) -> Dict[str, int]:
    """Re-match ALL detected faces in SQLite against all registered people using fast vectorized NumPy.
    Takes milliseconds even for tens of thousands of faces — no image re-scanning needed!
    """
    if threshold is None:
        threshold = get_similarity_threshold()

    ref_pids, ref_matrix = build_reference_index()

    with db_cursor() as (_, cur):
        face_rows = cur.execute(
            "SELECT id, embedding, embedding_dim, manual_person_id FROM detected_faces"
        ).fetchall()

        rej_rows = cur.execute("SELECT face_id, person_id FROM rejected_matches").fetchall()
        rejected_map: Dict[int, set] = {}
        for r in rej_rows:
            rejected_map.setdefault(int(r["face_id"]), set()).add(int(r["person_id"]))

        if not face_rows:
            return {"total_faces": 0, "matched_faces": 0}

        if ref_matrix is None or len(ref_pids) == 0:
            cur.execute(
                "UPDATE detected_faces SET matched_person_id = manual_person_id, "
                "similarity = CASE WHEN manual_person_id IS NOT NULL THEN 1.0 ELSE 0.0 END"
            )
            matched_cnt = cur.execute(
                "SELECT COUNT(*) FROM detected_faces WHERE matched_person_id IS NOT NULL"
            ).fetchone()[0]
            return {"total_faces": len(face_rows), "matched_faces": matched_cnt}

        ref_dim = ref_matrix.shape[1]
        updates: List[Tuple[Optional[int], float, int]] = []
        matched_count = 0

        # Batch compatible embeddings for vectorized matrix multiplication
        auto_face_ids: List[int] = []
        auto_embeddings: List[np.ndarray] = []

        for row in face_rows:
            fid = int(row["id"])
            manual_pid = row["manual_person_id"]
            if manual_pid is not None:
                updates.append((int(manual_pid), 1.0, fid))
                matched_count += 1
                continue
            if int(row["embedding_dim"]) != ref_dim:
                updates.append((None, 0.0, fid))
                continue
            auto_face_ids.append(fid)
            auto_embeddings.append(blob_to_embedding(row["embedding"], ref_dim))

        if auto_embeddings:
            # Process in chunks of 4096 faces to keep memory tiny
            chunk_size = 4096
            unique_pids = sorted(set(ref_pids))
            pid_to_indices: Dict[int, List[int]] = {pid: [] for pid in unique_pids}
            for idx, pid in enumerate(ref_pids):
                pid_to_indices[pid].append(idx)

            for start in range(0, len(auto_embeddings), chunk_size):
                end = min(start + chunk_size, len(auto_embeddings))
                face_mat = np.stack(auto_embeddings[start:end], axis=0).astype(np.float32)
                sim_mat = face_mat @ ref_matrix.T  # shape: (chunk, num_ref_rows)

                # Collapse columns to max score per person -> shape: (chunk, num_people)
                person_scores = np.empty((end - start, len(unique_pids)), dtype=np.float32)
                for col_i, pid in enumerate(unique_pids):
                    idxs = pid_to_indices[pid]
                    if len(idxs) == 1:
                        person_scores[:, col_i] = sim_mat[:, idxs[0]]
                    else:
                        person_scores[:, col_i] = np.max(sim_mat[:, idxs], axis=1)

                for local_i in range(end - start):
                    fid = auto_face_ids[start + local_i]
                    scores_row = person_scores[local_i]
                    rej_set = rejected_map.get(fid)
                    if rej_set:
                        scores_row = scores_row.copy()
                        for col_i, pid in enumerate(unique_pids):
                            if pid in rej_set:
                                scores_row[col_i] = -1.0

                    best_col = int(np.argmax(scores_row))
                    best_sim = float(scores_row[best_col])
                    if best_sim >= threshold:
                        updates.append((unique_pids[best_col], best_sim, fid))
                        matched_count += 1
                    else:
                        updates.append((None, max(0.0, best_sim), fid))

        cur.executemany(
            "UPDATE detected_faces SET matched_person_id = ?, similarity = ? WHERE id = ?",
            updates,
        )

    return {"total_faces": len(face_rows), "matched_faces": matched_count}


# Singleton engine instance
face_engine = FaceEngine()
