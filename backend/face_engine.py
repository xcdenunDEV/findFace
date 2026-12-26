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
    DEFAULT_MODEL_PROFILE,
    DETECTION_MAX_SIDE,
    DETECTION_NMS_THRESHOLD,
    DETECTION_SCORE_THRESHOLD,
    FACE_CROP_SIZE,
    FACES_DIR,
    MODEL_PROFILES,
    MODELS_DIR,
    REFS_DIR,
    SFACE_MODEL_PATH,
    SFACE_MODEL_URL,
    THUMB_MAX_SIZE,
    YUNET_MODEL_PATH,
    YUNET_MODEL_URL,
)
from .database import (
    blob_to_embedding,
    db_cursor,
    embedding_to_blob,
    get_setting,
    get_similarity_threshold,
    set_setting,
)

# Standard 5-point ArcFace alignment template (112x112)
# Order: left_eye (viewer left), right_eye (viewer right), nose_tip, left_mouth, right_mouth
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


def save_reference_face_region(
    bgr: np.ndarray,
    bbox_px: Tuple[float, float, float, float],
    dest_path: Path,
    margin: float = 0.85,
    max_side: int = 900,
) -> None:
    """Save a generously padded high-res face region for use as a stored reference photo."""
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
    if max(img.width, img.height) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(dest_path), format="JPEG", quality=92, optimize=True)


def align_face_112_from_kps(
    bgr: np.ndarray,
    kps: np.ndarray,
    bbox_xywh: Tuple[float, float, float, float],
) -> np.ndarray:
    """Warp face to standard 112x112 ArcFace alignment using 5 facial landmarks (shape 5x2)."""
    landmarks = np.asarray(kps, dtype=np.float32).reshape(5, 2)
    M, _ = cv2.estimateAffinePartial2D(landmarks, ARCFACE_TEMPLATE_112, method=cv2.LMEDS)
    if M is None:
        h, w = bgr.shape[:2]
        x, y, bw, bh = bbox_xywh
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


def align_face_112(bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray:
    """Warp face to standard 112x112 ArcFace alignment using 5 YuNet landmarks."""
    kps = np.array(
        [
            [face_row[4], face_row[5]],
            [face_row[6], face_row[7]],
            [face_row[8], face_row[9]],
            [face_row[10], face_row[11]],
            [face_row[12], face_row[13]],
        ],
        dtype=np.float32,
    )
    return align_face_112_from_kps(
        bgr,
        kps,
        (float(face_row[0]), float(face_row[1]), float(face_row[2]), float(face_row[3])),
    )


def _download_file(
    url: str,
    dest: Path,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "FindFaceLocal/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp_path, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            if progress_cb:
                progress_cb(downloaded, total)
    os.replace(tmp_path, dest)


def _nms_xyxy(dets: np.ndarray, iou_thresh: float = 0.4) -> List[int]:
    """Fast pure-NumPy Non-Maximum Suppression for [x1, y1, x2, y2, score] rows."""
    x1 = dets[:, 0]
    y1 = dets[:, 1]
    x2 = dets[:, 2]
    y2 = dets[:, 3]
    scores = dets[:, 4]
    areas = np.maximum(0.0, x2 - x1 + 1.0) * np.maximum(0.0, y2 - y1 + 1.0)
    order = scores.argsort()[::-1]

    keep: List[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1.0)
        h = np.maximum(0.0, yy2 - yy1 + 1.0)
        inter = w * h
        ovr = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
        inds = np.where(ovr <= iou_thresh)[0]
        order = order[inds + 1]
    return keep


class SCRFDDetector:
    """Pure ONNXRuntime InsightFace SCRFD-10G face & 5-point landmark detector (no Cython deps)."""

    def __init__(self, model_path: Path, ort_session: Any, input_size: Tuple[int, int] = (640, 640)) -> None:
        self.model_path = model_path
        self.session = ort_session
        self.input_name = self.session.get_inputs()[0].name
        self.input_size = input_size
        self.fmc = 3
        self.strides = [8, 16, 32]
        self.num_anchors = 2
        self._center_cache: Dict[Tuple[int, int, int], np.ndarray] = {}

    def _anchor_centers(self, height: int, width: int, stride: int) -> np.ndarray:
        key = (height, width, stride)
        cached = self._center_cache.get(key)
        if cached is not None:
            return cached
        centers = np.stack(np.mgrid[:height, :width][::-1], axis=-1).astype(np.float32)
        centers = (centers * stride).reshape((-1, 2))
        if self.num_anchors > 1:
            centers = np.stack([centers] * self.num_anchors, axis=1).reshape((-1, 2))
        self._center_cache[key] = centers
        return centers

    def detect(
        self,
        bgr: np.ndarray,
        score_threshold: float = 0.50,
        nms_threshold: float = 0.40,
    ) -> List[Tuple[Tuple[float, float, float, float], np.ndarray, float]]:
        """Detect faces in BGR image. Returns list of ((x, y, w, h), kps_5x2, score)."""
        orig_h, orig_w = bgr.shape[:2]
        in_w, in_h = self.input_size

        im_ratio = float(orig_h) / float(orig_w)
        model_ratio = float(in_h) / float(in_w)
        if im_ratio > model_ratio:
            new_h = in_h
            new_w = max(1, int(round(new_h / im_ratio)))
        else:
            new_w = in_w
            new_h = max(1, int(round(new_w * im_ratio)))

        det_scale = float(new_h) / float(orig_h)
        resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        padded = np.zeros((in_h, in_w, 3), dtype=np.uint8)
        padded[:new_h, :new_w, :] = resized

        blob = cv2.dnn.blobFromImage(
            padded,
            1.0 / 128.0,
            (in_w, in_h),
            (127.5, 127.5, 127.5),
            swapRB=True,
        )
        net_outs = self.session.run(None, {self.input_name: blob})

        scores_list: List[np.ndarray] = []
        bboxes_list: List[np.ndarray] = []
        kpss_list: List[np.ndarray] = []

        for idx, stride in enumerate(self.strides):
            scores = net_outs[idx]
            bbox_preds = net_outs[idx + self.fmc] * stride
            kps_preds = net_outs[idx + self.fmc * 2] * stride

            scores = scores.reshape(-1)
            bbox_preds = bbox_preds.reshape(-1, 4)
            kps_preds = kps_preds.reshape(-1, 10)

            feat_h = in_h // stride
            feat_w = in_w // stride
            centers = self._anchor_centers(feat_h, feat_w, stride)

            pos_inds = np.where(scores >= score_threshold)[0]
            if pos_inds.size == 0:
                continue

            pos_scores = scores[pos_inds]
            pos_centers = centers[pos_inds]
            pos_bbox = bbox_preds[pos_inds]
            pos_kps = kps_preds[pos_inds]

            x1 = pos_centers[:, 0] - pos_bbox[:, 0]
            y1 = pos_centers[:, 1] - pos_bbox[:, 1]
            x2 = pos_centers[:, 0] + pos_bbox[:, 2]
            y2 = pos_centers[:, 1] + pos_bbox[:, 3]
            boxes = np.stack([x1, y1, x2, y2], axis=-1)

            kps = np.empty((pos_inds.size, 5, 2), dtype=np.float32)
            for k in range(5):
                kps[:, k, 0] = pos_centers[:, 0] + pos_kps[:, k * 2]
                kps[:, k, 1] = pos_centers[:, 1] + pos_kps[:, k * 2 + 1]

            scores_list.append(pos_scores)
            bboxes_list.append(boxes)
            kpss_list.append(kps)

        if not scores_list:
            return []

        all_scores = np.concatenate(scores_list, axis=0)
        all_bboxes = np.concatenate(bboxes_list, axis=0) / det_scale
        all_kpss = np.concatenate(kpss_list, axis=0) / det_scale

        dets = np.hstack([all_bboxes, all_scores[:, None]]).astype(np.float32)
        keep = _nms_xyxy(dets, iou_thresh=nms_threshold)

        results: List[Tuple[Tuple[float, float, float, float], np.ndarray, float]] = []
        for i in keep:
            bx1, by1, bx2, by2, sc = dets[i]
            ox = max(0.0, float(bx1))
            oy = max(0.0, float(by1))
            obw = max(1.0, min(float(bx2 - bx1), orig_w - ox))
            obh = max(1.0, min(float(by2 - by1), orig_h - oy))
            results.append(((ox, oy, obw, obh), all_kpss[i], float(sc)))
        return results


def _resolve_saved_profile_id() -> str:
    saved = get_setting("engine_profile", "")
    if saved in MODEL_PROFILES:
        return saved
    legacy = get_setting("recognizer_model", "")
    if legacy == "sface":
        return "sface"
    return DEFAULT_MODEL_PROFILE


def _is_profile_downloaded(profile: Dict[str, Any]) -> bool:
    det_path = MODELS_DIR / profile["detector_file"]
    rec_path = MODELS_DIR / profile["recognizer_file"]
    min_det = int(profile.get("min_detector_bytes", 100_000))
    min_rec = int(profile.get("min_recognizer_bytes", 5_000_000))
    return (
        det_path.exists()
        and det_path.stat().st_size >= min_det
        and rec_path.exists()
        and rec_path.stat().st_size >= min_rec
    )


class FaceEngine:
    """Thread-safe local multi-model face detection & recognition engine (100% offline once cached)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._profile_id: str = DEFAULT_MODEL_PROFILE
        self._detector_kind: str = "yunet"
        self._yunet_detector = None
        self._scrfd_detector: Optional[SCRFDDetector] = None
        self._ort_session = None
        self._ort_input_name: Optional[str] = None
        self._ort_supports_batch: bool = False
        self._sface = None
        self._recognizer_backend: str = "uninitialized"
        self._embedding_dim: int = 0
        self._ready = False
        self._switching = False
        self._download_progress: int = 0
        self._init_error: Optional[str] = None
        self._status_message: str = "Menunggu inisialisasi model..."

    @property
    def profile_id(self) -> str:
        return self._profile_id

    @property
    def status(self) -> Dict[str, Any]:
        indexed_profile = get_setting("indexed_engine_profile", "") or self._profile_id
        with db_cursor() as (_, cur):
            photos_cnt = cur.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        needs_rescan = bool(photos_cnt > 0 and indexed_profile and indexed_profile != self._profile_id)
        prof = MODEL_PROFILES.get(self._profile_id, MODEL_PROFILES[DEFAULT_MODEL_PROFILE])
        return {
            "ready": self._ready,
            "switching": self._switching,
            "download_progress": self._download_progress,
            "profile_id": self._profile_id,
            "profile_name": prof["name"],
            "detector": self._detector_kind,
            "detector_label": prof["detector_label"],
            "backend": self._recognizer_backend,
            "recognizer_label": prof["recognizer_label"],
            "embedding_dim": self._embedding_dim,
            "indexed_profile_id": indexed_profile,
            "needs_rescan": needs_rescan,
            "cpu_threads": max(1, min(4, os.cpu_count() or 2)),
            "message": self._status_message,
            "error": self._init_error,
        }

    def list_profiles(self) -> List[Dict[str, Any]]:
        indexed_profile = get_setting("indexed_engine_profile", "") or self._profile_id
        items: List[Dict[str, Any]] = []
        for pid, p in MODEL_PROFILES.items():
            downloaded = _is_profile_downloaded(p)
            items.append(
                {
                    "id": pid,
                    "name": p["name"],
                    "badge": p["badge"],
                    "detector_label": p["detector_label"],
                    "recognizer_label": p["recognizer_label"],
                    "embedding_dim": p["embedding_dim"],
                    "download_size_mb": p["download_size_mb"],
                    "recommended_threshold": p["recommended_threshold"],
                    "speed_label": p["speed_label"],
                    "accuracy_label": p["accuracy_label"],
                    "description": p["description"],
                    "downloaded": downloaded,
                    "active": pid == self._profile_id,
                    "indexed": pid == indexed_profile,
                }
            )
        return items

    def _make_ort_session_options(self):
        import onnxruntime as ort

        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
        sess_opts.inter_op_num_threads = 1
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess_opts.log_severity_level = 3
        return sess_opts

    def _download_pack_members(self, profile: Dict[str, Any]) -> None:
        det_member = profile.get("detector_zip_member")
        rec_member = profile.get("recognizer_zip_member")
        det_dest = MODELS_DIR / profile["detector_file"]
        rec_dest = MODELS_DIR / profile["recognizer_file"]
        min_det = int(profile.get("min_detector_bytes", 100_000))
        min_rec = int(profile.get("min_recognizer_bytes", 5_000_000))

        need_det = bool(det_member) and (not det_dest.exists() or det_dest.stat().st_size < min_det)
        need_rec = bool(rec_member) and (not rec_dest.exists() or rec_dest.stat().st_size < min_rec)
        if not need_det and not need_rec:
            return

        pack_url = profile["pack_url"]
        zip_path = MODELS_DIR / f"{profile['id']}.zip"
        label = profile["name"]

        def _on_progress(done_b: int, total_b: int) -> None:
            if total_b > 0:
                pct = min(99, int(done_b * 100 / total_b))
                self._download_progress = pct
                done_mb = done_b / (1024 * 1024)
                tot_mb = total_b / (1024 * 1024)
                self._status_message = f"Mengunduh {label}... {done_mb:.1f} / {tot_mb:.0f} MB ({pct}%)"
            else:
                done_mb = done_b / (1024 * 1024)
                self._status_message = f"Mengunduh {label}... {done_mb:.1f} MB"

        self._download_progress = 2
        self._status_message = f"Mengunduh paket model {label} (~{profile['download_size_mb']} MB)..."
        _download_file(pack_url, zip_path, progress_cb=_on_progress)

        self._status_message = f"Mengekstrak file ONNX untuk {label}..."
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            if need_det and det_member:
                match = next((n for n in names if n.endswith(det_member)), None)
                if not match:
                    raise RuntimeError(f"{det_member} tidak ditemukan dalam {zip_path.name}")
                with zf.open(match) as src, open(det_dest, "wb") as dst:
                    dst.write(src.read())
            if need_rec and rec_member:
                match = next((n for n in names if n.endswith(rec_member)), None)
                if not match:
                    raise RuntimeError(f"{rec_member} tidak ditemukan dalam {zip_path.name}")
                with zf.open(match) as src, open(rec_dest, "wb") as dst:
                    dst.write(src.read())

        try:
            zip_path.unlink(missing_ok=True)
        except OSError:
            pass
        self._download_progress = 100

    def _load_profile_locked(self, profile_id: str) -> None:
        if profile_id not in MODEL_PROFILES:
            raise ValueError(f"Profil model tidak dikenal: {profile_id}")

        profile = MODEL_PROFILES[profile_id]
        self._init_error = None
        self._download_progress = 0

        # Ensure required files exist (download once if missing)
        if profile["detector"] == "yunet":
            if not YUNET_MODEL_PATH.exists() or YUNET_MODEL_PATH.stat().st_size < 100_000:
                self._status_message = "Mengunduh detektor wajah YuNet (~230 KB)..."
                _download_file(YUNET_MODEL_URL, YUNET_MODEL_PATH)

        if profile.get("pack_url"):
            self._download_pack_members(profile)

        # Initialize Detector
        self._status_message = f"Memuat detektor {profile['detector_label']}..."
        if profile["detector"] == "scrfd":
            import onnxruntime as ort

            det_path = MODELS_DIR / profile["detector_file"]
            det_sess = ort.InferenceSession(
                str(det_path),
                sess_options=self._make_ort_session_options(),
                providers=["CPUExecutionProvider"],
            )
            self._scrfd_detector = SCRFDDetector(det_path, det_sess, input_size=(640, 640))
            self._yunet_detector = None
            self._detector_kind = "scrfd"
        else:
            self._yunet_detector = cv2.FaceDetectorYN.create(
                str(YUNET_MODEL_PATH),
                "",
                (320, 320),
                DETECTION_SCORE_THRESHOLD,
                DETECTION_NMS_THRESHOLD,
                5000,
            )
            self._scrfd_detector = None
            self._detector_kind = "yunet"

        # Initialize Recognizer
        self._status_message = f"Memuat pengenal {profile['recognizer_label']}..."
        if profile["recognizer"] == "sface":
            if not SFACE_MODEL_PATH.exists() or SFACE_MODEL_PATH.stat().st_size < 10_000_000:
                self._status_message = "Mengunduh model pengenalan wajah SFace (~38 MB)..."
                _download_file(SFACE_MODEL_URL, SFACE_MODEL_PATH)
            self._sface = cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")
            self._ort_session = None
            self._ort_input_name = None
            self._embedding_dim = 128
            self._recognizer_backend = "sface"
        else:
            import onnxruntime as ort

            rec_path = MODELS_DIR / profile["recognizer_file"]
            sess = ort.InferenceSession(
                str(rec_path),
                sess_options=self._make_ort_session_options(),
                providers=["CPUExecutionProvider"],
            )
            input_name = sess.get_inputs()[0].name
            dummy = np.zeros((1, 3, 112, 112), dtype=np.float32)
            out = sess.run(None, {input_name: dummy})[0]
            dim = int(out.reshape(-1).shape[0])
            supports_batch = False
            try:
                dummy2 = np.zeros((2, 3, 112, 112), dtype=np.float32)
                out2 = sess.run(None, {input_name: dummy2})[0]
                if out2.shape == (2, dim):
                    supports_batch = True
            except Exception:
                supports_batch = False

            self._ort_session = sess
            self._ort_input_name = input_name
            self._ort_supports_batch = supports_batch
            self._sface = None
            self._embedding_dim = dim
            self._recognizer_backend = profile["recognizer"]

        self._profile_id = profile_id
        set_setting("engine_profile", profile_id)
        set_setting("recognizer_model", self._recognizer_backend)
        if not get_setting("indexed_engine_profile", ""):
            set_setting("indexed_engine_profile", profile_id)

        self._ready = True
        self._download_progress = 0
        self._status_message = f"Siap ({profile['name']}, {self._embedding_dim}D)"

    def ensure_models(self, prefer_arcface: bool = True) -> None:
        with self._lock:
            if self._ready:
                return
            target_profile = _resolve_saved_profile_id()
            if not prefer_arcface:
                target_profile = "sface"
            try:
                self._load_profile_locked(target_profile)
            except Exception as err:
                # Fallback gracefully to SFace if primary ONNX pack fails
                if target_profile != "sface":
                    try:
                        self._status_message = f"Fallback ke SFace ({err})..."
                        self._load_profile_locked("sface")
                        return
                    except Exception as sf_err:
                        self._init_error = str(sf_err)
                        self._status_message = f"Gagal memuat model: {sf_err}"
                        raise
                self._init_error = str(err)
                self._status_message = f"Gagal memuat model: {err}"
                raise

    def reembed_all_references(self) -> Dict[str, int]:
        """Re-compute embeddings for all registered person_references using the currently active engine."""
        self.ensure_models()
        with db_cursor() as (_, cur):
            rows = cur.execute(
                "SELECT id, person_id, image_path, face_crop_path FROM person_references ORDER BY id ASC"
            ).fetchall()

        if not rows:
            return {"total": 0, "updated": 0, "failed": 0}

        updated = 0
        failed = 0
        updates: List[Tuple[bytes, int, float, int]] = []

        for r in rows:
            ref_id = int(r["id"])
            img_path = REFS_DIR / r["image_path"] if r["image_path"] else None
            crop_path = FACES_DIR / r["face_crop_path"] if r["face_crop_path"] else None
            target_file = None
            if img_path and img_path.exists():
                target_file = img_path
            elif crop_path and crop_path.exists():
                target_file = crop_path

            if target_file is None:
                failed += 1
                continue

            try:
                bgr, _, _ = load_image_bgr(target_file)
                face_info, _ = self.extract_primary_reference_face(bgr)
                if face_info is None and crop_path and crop_path.exists() and target_file != crop_path:
                    bgr, _, _ = load_image_bgr(crop_path)
                    face_info, _ = self.extract_primary_reference_face(bgr)
                if face_info is None:
                    failed += 1
                    continue
                blob, dim = embedding_to_blob(face_info["embedding"])
                updates.append((blob, dim, float(face_info["score"]), ref_id))
                updated += 1
            except Exception:
                failed += 1

        if updates:
            with db_cursor() as (_, cur):
                cur.executemany(
                    "UPDATE person_references SET embedding = ?, embedding_dim = ?, det_score = ? WHERE id = ?",
                    updates,
                )

        return {"total": len(rows), "updated": updated, "failed": failed}

    def switch_profile_async(
        self,
        profile_id: str,
        auto_rescan: bool = False,
        on_ready_rescan: Optional[Callable[[], None]] = None,
    ) -> Dict[str, Any]:
        if profile_id not in MODEL_PROFILES:
            raise ValueError(f"Profil model tidak ditemukan: {profile_id}")

        with self._lock:
            if self._switching:
                raise RuntimeError("Sedang mengganti model AI. Tunggu hingga selesai.")
            self._switching = True
            self._ready = False
            self._init_error = None
            self._download_progress = 0
            prof = MODEL_PROFILES[profile_id]
            self._status_message = f"Menyiapkan model {prof['name']}..."

        def _worker() -> None:
            try:
                with self._lock:
                    self._load_profile_locked(profile_id)
                self._status_message = "Menghitung ulang embedding foto bahan orang terdaftar..."
                reembed_res = self.reembed_all_references()
                indexed_profile = get_setting("indexed_engine_profile", "")
                prof_name = MODEL_PROFILES[profile_id]["name"]

                if indexed_profile == profile_id:
                    recompute_all_matches()
                    self._status_message = f"Siap ({prof_name}, {self._embedding_dim}D)"
                else:
                    self._status_message = (
                        f"Siap ({prof_name}, {self._embedding_dim}D) · "
                        f"{reembed_res['updated']} bahan diperbarui"
                    )
                    if auto_rescan and on_ready_rescan:
                        on_ready_rescan()
            except Exception as e:
                self._init_error = str(e)
                self._status_message = f"Gagal mengganti model: {e}"
            finally:
                self._switching = False

        threading.Thread(target=_worker, daemon=True, name="ModelSwitcher").start()
        return self.status

    def _extract_embeddings_batch_locked(
        self,
        bgr: np.ndarray,
        detections: List[Tuple[Tuple[float, float, float, float], np.ndarray, Optional[np.ndarray]]],
    ) -> List[np.ndarray]:
        """Batch-extract L2-normalized embeddings for all faces in a photo.
        `detections`: list of (bbox_xywh, kps_5x2, optional_yunet_row)
        """
        if not detections:
            return []

        if self._ort_session is not None:
            blobs: List[np.ndarray] = []
            for bbox_xywh, kps, _ in detections:
                aligned = align_face_112_from_kps(bgr, kps, bbox_xywh)
                # Normalize BGR->RGB (x - 127.5) / 127.5 -> CHW float32
                rgb = cv2.cvtColor(aligned, cv2.COLOR_BGR2RGB).astype(np.float32)
                rgb = (rgb - 127.5) * (1.0 / 127.5)
                blobs.append(np.transpose(rgb, (2, 0, 1)))

            embeddings: List[np.ndarray] = []
            batch_limit = 16 if self._ort_supports_batch else 1
            for start in range(0, len(blobs), batch_limit):
                batch_arr = np.stack(blobs[start : start + batch_limit], axis=0).astype(np.float32)
                raw_out = self._ort_session.run(None, {self._ort_input_name: batch_arr})[0]
                raw_out = np.asarray(raw_out, dtype=np.float32).reshape(len(batch_arr), -1)
                norms = np.linalg.norm(raw_out, axis=1, keepdims=True)
                norms = np.where(norms > 0, norms, 1.0)
                normed = raw_out / norms
                for row_vec in normed:
                    embeddings.append(row_vec)
            return embeddings

        if self._sface is not None:
            embeddings = []
            for bbox_xywh, kps, yunet_row in detections:
                if yunet_row is not None:
                    aligned = self._sface.alignCrop(bgr, yunet_row)
                else:
                    aligned = align_face_112_from_kps(bgr, kps, bbox_xywh)
                feat = self._sface.feature(aligned).reshape(-1).astype(np.float32)
                norm = float(np.linalg.norm(feat))
                if norm > 0:
                    feat = feat / norm
                embeddings.append(feat)
            return embeddings

        raise RuntimeError("Face recognizer belum diinisialisasi")

    def detect_and_embed(
        self,
        bgr: np.ndarray,
        max_side: int = DETECTION_MAX_SIDE,
        score_threshold: Optional[float] = None,
        min_face_px: int = 24,
    ) -> List[Dict[str, Any]]:
        """Detect all faces in BGR image and compute L2-normalized embeddings (batch-accelerated)."""
        self.ensure_models()
        orig_h, orig_w = bgr.shape[:2]

        with self._lock:
            candidates: List[Tuple[Tuple[float, float, float, float], np.ndarray, float, Optional[np.ndarray]]] = []

            if self._detector_kind == "scrfd" and self._scrfd_detector is not None:
                scrfd_thresh = score_threshold if score_threshold is not None else 0.50
                raw_scrfd = self._scrfd_detector.detect(
                    bgr,
                    score_threshold=scrfd_thresh,
                    nms_threshold=0.40,
                )
                for bbox_px, kps, sc in raw_scrfd:
                    if bbox_px[2] < min_face_px or bbox_px[3] < min_face_px:
                        continue
                    candidates.append((bbox_px, kps, sc, None))
            else:
                yunet_thresh = score_threshold if score_threshold is not None else DETECTION_SCORE_THRESHOLD
                scale = 1.0
                if max(orig_h, orig_w) > max_side:
                    scale = max_side / float(max(orig_h, orig_w))
                    det_w = max(32, int(round(orig_w * scale)))
                    det_h = max(32, int(round(orig_h * scale)))
                    det_img = cv2.resize(bgr, (det_w, det_h), interpolation=cv2.INTER_AREA)
                else:
                    det_w, det_h = orig_w, orig_h
                    det_img = bgr

                self._yunet_detector.setScoreThreshold(yunet_thresh)
                self._yunet_detector.setInputSize((det_w, det_h))
                _, raw_faces = self._yunet_detector.detect(det_img)

                if raw_faces is not None and len(raw_faces) > 0:
                    inv_scale = 1.0 / scale
                    for row in raw_faces:
                        det_score = float(row[14])
                        bw, bh = float(row[2]), float(row[3])
                        if bw < min_face_px * scale or bh < min_face_px * scale:
                            continue
                        orig_row = row.copy()
                        orig_row[0:14] = orig_row[0:14] * inv_scale
                        ox = max(0.0, float(orig_row[0]))
                        oy = max(0.0, float(orig_row[1]))
                        obw = max(1.0, min(float(orig_row[2]), orig_w - ox))
                        obh = max(1.0, min(float(orig_row[3]), orig_h - oy))
                        kps = np.array(
                            [
                                [orig_row[4], orig_row[5]],
                                [orig_row[6], orig_row[7]],
                                [orig_row[8], orig_row[9]],
                                [orig_row[10], orig_row[11]],
                                [orig_row[12], orig_row[13]],
                            ],
                            dtype=np.float32,
                        )
                        candidates.append(((ox, oy, obw, obh), kps, det_score, orig_row))

            if not candidates:
                return []

            embeddings = self._extract_embeddings_batch_locked(
                bgr,
                [(c[0], c[1], c[3]) for c in candidates],
            )

            results: List[Dict[str, Any]] = []
            for (bbox_px, _, det_score, _), emb in zip(candidates, embeddings):
                ox, oy, obw, obh = bbox_px
                results.append(
                    {
                        "bbox_px": bbox_px,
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

            results.sort(key=lambda f: (f["bbox_px"][2] * f["bbox_px"][3]), reverse=True)
            return results

    def extract_primary_reference_face(
        self, bgr: np.ndarray
    ) -> Tuple[Optional[Dict[str, Any]], int]:
        """For reference photos (1-5 per person): detect faces and pick the most prominent clear face."""
        thresh = 0.42 if self._detector_kind == "scrfd" else 0.55
        faces = self.detect_and_embed(bgr, max_side=1280, score_threshold=thresh, min_face_px=28)
        if not faces:
            return None, 0
        return faces[0], len(faces)


def build_reference_index() -> Tuple[List[int], Optional[np.ndarray]]:
    """Build a vectorized reference embedding index for fast NumPy matching."""
    with db_cursor() as (_, cur):
        rows = cur.execute(
            "SELECT person_id, embedding, embedding_dim FROM person_references ORDER BY person_id, id"
        ).fetchall()

    if not rows:
        return [], None

    grouped: Dict[int, List[np.ndarray]] = {}
    target_dim = face_engine._embedding_dim or None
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

    sims = ref_matrix @ emb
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
    """Re-match ALL detected faces in SQLite against all registered people using fast vectorized NumPy."""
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
            chunk_size = 4096
            unique_pids = sorted(set(ref_pids))
            pid_to_indices: Dict[int, List[int]] = {pid: [] for pid in unique_pids}
            for idx, pid in enumerate(ref_pids):
                pid_to_indices[pid].append(idx)

            for start in range(0, len(auto_embeddings), chunk_size):
                end = min(start + chunk_size, len(auto_embeddings))
                face_mat = np.stack(auto_embeddings[start:end], axis=0).astype(np.float32)
                sim_mat = face_mat @ ref_matrix.T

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
