from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
REFS_DIR = DATA_DIR / "references"
THUMBS_DIR = DATA_DIR / "thumbs"
FACES_DIR = DATA_DIR / "faces"
FACE_PREVIEWS_DIR = DATA_DIR / "face_previews"
DB_PATH = DATA_DIR / "findface.db"
FRONTEND_DIR = BASE_DIR / "frontend"

# Ensure required directories exist
for d in (DATA_DIR, MODELS_DIR, REFS_DIR, THUMBS_DIR, FACES_DIR, FACE_PREVIEWS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Supported photo extensions
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".jfif"
}

# Face detection & recognition ONNX models (100% free, local, offline after first download)
# YuNet (OpenCV Zoo) for fast & accurate multi-face detection
YUNET_MODEL_NAME = "face_detection_yunet_2023mar.onnx"
YUNET_MODEL_PATH = MODELS_DIR / YUNET_MODEL_NAME
YUNET_MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx"
)

# SFace (OpenCV Zoo) for lightweight 128D face recognition embeddings
SFACE_MODEL_NAME = "face_recognition_sface_2021dec.onnx"
SFACE_MODEL_PATH = MODELS_DIR / SFACE_MODEL_NAME
SFACE_MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_recognition_sface/face_recognition_sface_2021dec.onnx"
)

# InsightFace Model Packs (downloaded once as official GitHub release zips, extracted to models/)
ARCFACE_MODEL_NAME = "w600k_mbf.onnx"
ARCFACE_MODEL_PATH = MODELS_DIR / ARCFACE_MODEL_NAME
BUFFALO_S_URL = (
    "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip"
)
BUFFALO_L_URL = (
    "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
)
ANTELOPEV2_URL = (
    "https://github.com/deepinsight/insightface/releases/download/v0.7/antelopev2.zip"
)

# Selectable Offline Multi-Model Engine Registry
MODEL_PROFILES = {
    "buffalo_s": {
        "id": "buffalo_s",
        "name": "Cepat (Buffalo-S)",
        "badge": "Cepat",
        "detector": "yunet",
        "detector_label": "YuNet",
        "recognizer": "arcface_w600k_mbf",
        "recognizer_label": "ArcFace MobileFaceNet (w600k_mbf)",
        "embedding_dim": 512,
        "download_size_mb": 13,
        "recommended_threshold": 0.40,
        "speed_label": "Sangat Cepat",
        "accuracy_label": "Baik",
        "description": "Ringan dan sangat cepat di CPU ultrabook. Ideal untuk pemindaian kilat dan koleksi foto yang sudah terindeks sebelumnya.",
        "pack_url": BUFFALO_S_URL,
        "detector_file": YUNET_MODEL_NAME,
        "recognizer_file": "w600k_mbf.onnx",
        "detector_zip_member": None,
        "recognizer_zip_member": "w600k_mbf.onnx",
        "min_recognizer_bytes": 5_000_000,
    },
    "buffalo_l": {
        "id": "buffalo_l",
        "name": "Akurat (Buffalo-L)",
        "badge": "Rekomendasi",
        "detector": "scrfd",
        "detector_label": "SCRFD-10G",
        "recognizer": "arcface_w600k_r50",
        "recognizer_label": "ArcFace ResNet-50 (w600k_r50)",
        "embedding_dim": 512,
        "download_size_mb": 183,
        "recommended_threshold": 0.38,
        "speed_label": "Seimbang (Batch CPU)",
        "accuracy_label": "Sangat Tinggi",
        "description": "Titik seimbang terbaik untuk ThinkPad CPU 4-core & RAM 16 GB. Sangat tajam untuk foto grup ramai, wajah kecil, miring, kacamata, dan ruang redup.",
        "pack_url": BUFFALO_L_URL,
        "detector_file": "det_10g.onnx",
        "recognizer_file": "w600k_r50.onnx",
        "detector_zip_member": "det_10g.onnx",
        "recognizer_zip_member": "w600k_r50.onnx",
        "min_detector_bytes": 5_000_000,
        "min_recognizer_bytes": 80_000_000,
    },
    "antelopev2": {
        "id": "antelopev2",
        "name": "Maksimal (AntelopeV2)",
        "badge": "Akurasi Tertinggi",
        "detector": "scrfd",
        "detector_label": "SCRFD-10G",
        "recognizer": "arcface_glintr100",
        "recognizer_label": "Glint360K ResNet-100 (glintr100)",
        "embedding_dim": 512,
        "download_size_mb": 266,
        "recommended_threshold": 0.38,
        "speed_label": "Lebih Lambat di CPU",
        "accuracy_label": "Maksimal",
        "description": "Model ResNet-100 berakurasi paling tinggi untuk membedakan wajah sangat mirip atau sudut sulit. Cocok saat scan bisa ditinggal berjalan di latar belakang.",
        "pack_url": ANTELOPEV2_URL,
        "detector_file": "scrfd_10g_bnkps.onnx",
        "recognizer_file": "glintr100.onnx",
        "detector_zip_member": "scrfd_10g_bnkps.onnx",
        "recognizer_zip_member": "glintr100.onnx",
        "min_detector_bytes": 5_000_000,
        "min_recognizer_bytes": 120_000_000,
    },
    "sface": {
        "id": "sface",
        "name": "Ultra Ringan (SFace)",
        "badge": "Ringan",
        "detector": "yunet",
        "detector_label": "YuNet",
        "recognizer": "sface",
        "recognizer_label": "OpenCV SFace (128D)",
        "embedding_dim": 128,
        "download_size_mb": 38,
        "recommended_threshold": 0.38,
        "speed_label": "Tercepat",
        "accuracy_label": "Standar",
        "description": "Engine OpenCV murni paling hemat memori untuk komputer berspesifikasi terbatas atau pengujian cepat.",
        "pack_url": None,
        "detector_file": YUNET_MODEL_NAME,
        "recognizer_file": SFACE_MODEL_NAME,
        "detector_zip_member": None,
        "recognizer_zip_member": None,
        "min_recognizer_bytes": 10_000_000,
    },
}

DEFAULT_MODEL_PROFILE = "buffalo_s"

# Recognition defaults
MAX_REF_PHOTOS_PER_PERSON = 5
MIN_REF_PHOTOS_PER_PERSON = 1

# Detection image max side (1600px gives great balance of small-face recall in group photos + speed on CPU)
DETECTION_MAX_SIDE = 1600
DETECTION_SCORE_THRESHOLD = 0.65
DETECTION_NMS_THRESHOLD = 0.3

# Thumbnail dimensions
THUMB_MAX_SIZE = (480, 480)
FACE_CROP_SIZE = (180, 180)

# Default cosine similarity threshold (higher = stricter, fewer false positives)
# For ArcFace w600k_mbf: typical range 0.32 - 0.55, balanced default ~0.40
# For SFace: typical range 0.34 - 0.55, balanced default ~0.38
DEFAULT_SIMILARITY_THRESHOLD = 0.40

HOST = "127.0.0.1"
PORT = 8000
