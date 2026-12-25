from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
REFS_DIR = DATA_DIR / "references"
THUMBS_DIR = DATA_DIR / "thumbs"
FACES_DIR = DATA_DIR / "faces"
DB_PATH = DATA_DIR / "findface.db"
FRONTEND_DIR = BASE_DIR / "frontend"

# Ensure required directories exist
for d in (DATA_DIR, MODELS_DIR, REFS_DIR, THUMBS_DIR, FACES_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Supported photo extensions
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".jfif"
}

# Face detection & recognition ONNX models (100% free, local, offline after first download)
# YuNet (OpenCV Zoo) for fast & accurate multi-face detection (including small faces in group photos)
YUNET_MODEL_NAME = "face_detection_yunet_2023mar.onnx"
YUNET_MODEL_PATH = MODELS_DIR / YUNET_MODEL_NAME
YUNET_MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_detection_yunet/face_detection_yunet_2023mar.onnx"
)

# SFace (OpenCV Zoo) for face recognition embeddings (paired natively with YuNet landmarks)
SFACE_MODEL_NAME = "face_recognition_sface_2021dec.onnx"
SFACE_MODEL_PATH = MODELS_DIR / SFACE_MODEL_NAME
SFACE_MODEL_URL = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/"
    "face_recognition_sface/face_recognition_sface_2021dec.onnx"
)

# InsightFace ArcFace (w600k_mbf.onnx from buffalo_s) optional/preferred high-accuracy recognizer
ARCFACE_MODEL_NAME = "w600k_mbf.onnx"
ARCFACE_MODEL_PATH = MODELS_DIR / ARCFACE_MODEL_NAME
BUFFALO_S_URL = (
    "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip"
)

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
