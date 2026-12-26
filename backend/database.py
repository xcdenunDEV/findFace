import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path, PurePath
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .config import DB_PATH, DEFAULT_SIMILARITY_THRESHOLD

_db_lock = threading.RLock()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def db_cursor():
    with _db_lock:
        conn = get_connection()
        try:
            cur = conn.cursor()
            yield conn, cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    with db_cursor() as (_, cur):
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS people (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                role TEXT DEFAULT '',
                avatar_path TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS person_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                image_path TEXT NOT NULL,
                face_crop_path TEXT DEFAULT '',
                embedding BLOB NOT NULL,
                embedding_dim INTEGER NOT NULL,
                det_score REAL DEFAULT 0.0,
                original_filename TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS source_folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                last_scanned_at TEXT,
                photo_count INTEGER DEFAULT 0,
                face_count INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_folder_id INTEGER REFERENCES source_folders(id) ON DELETE CASCADE,
                file_path TEXT NOT NULL UNIQUE,
                filename TEXT NOT NULL,
                parent_folder_name TEXT NOT NULL,
                relative_folder TEXT DEFAULT '',
                file_size INTEGER DEFAULT 0,
                file_mtime REAL DEFAULT 0,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                thumb_path TEXT DEFAULT '',
                face_count INTEGER DEFAULT 0,
                scanned_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS detected_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
                bbox_x REAL NOT NULL,
                bbox_y REAL NOT NULL,
                bbox_w REAL NOT NULL,
                bbox_h REAL NOT NULL,
                det_score REAL DEFAULT 0.0,
                embedding BLOB NOT NULL,
                embedding_dim INTEGER NOT NULL,
                matched_person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
                similarity REAL DEFAULT 0.0,
                manual_person_id INTEGER REFERENCES people(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS rejected_matches (
                face_id INTEGER NOT NULL REFERENCES detected_faces(id) ON DELETE CASCADE,
                person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
                PRIMARY KEY (face_id, person_id)
            );

            CREATE TABLE IF NOT EXISTS export_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                destination_dir TEXT NOT NULL,
                mode TEXT NOT NULL,
                people_summary TEXT NOT NULL,
                total_files INTEGER DEFAULT 0,
                total_folders INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_photos_source_folder ON photos(source_folder_id);
            CREATE INDEX IF NOT EXISTS idx_photos_parent_folder ON photos(parent_folder_name);
            CREATE INDEX IF NOT EXISTS idx_photos_order ON photos(parent_folder_name COLLATE NOCASE, filename COLLATE NOCASE);
            CREATE INDEX IF NOT EXISTS idx_faces_photo ON detected_faces(photo_id);
            CREATE INDEX IF NOT EXISTS idx_faces_matched_person ON detected_faces(matched_person_id);
            CREATE INDEX IF NOT EXISTS idx_faces_matched_photo ON detected_faces(matched_person_id, photo_id);
            CREATE INDEX IF NOT EXISTS idx_refs_person ON person_references(person_id);
            """
        )

        # Seed default settings if absent
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            ("similarity_threshold", str(DEFAULT_SIMILARITY_THRESHOLD)),
        )
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            ("last_export_dir", ""),
        )
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            ("recognizer_model", ""),
        )

        _migrate_main_parent_folders(cur)


def extract_main_folder_name(img_path: Path, root_path: Path) -> Tuple[str, str]:
    """Return (main_folder_name, relative_folder) relative to root_path.

    For nested subfolders (e.g. DOK/EventA/FOTO/day2/img.jpg),
    main_folder_name is 'EventA' (the first folder under root_path DOK),
    while relative_folder preserves 'EventA\\FOTO\\day2'.
    If the image is directly inside root_path (DOK/img.jpg), both use root_path.name.
    """
    fallback = img_path.parent.name or root_path.name
    try:
        rel_path = img_path.parent.resolve().relative_to(root_path.resolve())
        parts = [seg for seg in rel_path.parts if seg not in ("", ".")]
        if parts:
            return parts[0], str(rel_path)
        root_name = root_path.name or fallback
        return root_name, root_name
    except ValueError:
        return fallback, fallback


def _migrate_main_parent_folders(cur: sqlite3.Cursor) -> None:
    """Ensure existing photos use the top-level folder under their source folder."""
    rows = cur.execute(
        """
        SELECT p.id, p.parent_folder_name, p.relative_folder
        FROM photos p
        """
    ).fetchall()
    updates: List[Tuple[str, int]] = []
    for r in rows:
        rel = (r["relative_folder"] or "").strip()
        if not rel or rel == ".":
            continue
        parts = [seg for seg in PurePath(rel).parts if seg not in ("", ".")]
        if not parts:
            continue
        main_folder = parts[0]
        if main_folder and main_folder != r["parent_folder_name"]:
            updates.append((main_folder, int(r["id"])))
    if updates:
        cur.executemany(
            "UPDATE photos SET parent_folder_name = ? WHERE id = ?",
            updates,
        )


def get_setting(key: str, default: str = "") -> str:
    with db_cursor() as (_, cur):
        row = cur.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with db_cursor() as (_, cur):
        cur.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


def get_similarity_threshold() -> float:
    try:
        return float(get_setting("similarity_threshold", str(DEFAULT_SIMILARITY_THRESHOLD)))
    except ValueError:
        return DEFAULT_SIMILARITY_THRESHOLD


def embedding_to_blob(emb: np.ndarray) -> Tuple[bytes, int]:
    arr = np.asarray(emb, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = arr / norm
    return arr.tobytes(), int(arr.shape[0])


def blob_to_embedding(blob: bytes, dim: int) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32, count=dim).copy()


def list_people_with_stats() -> List[Dict[str, Any]]:
    with db_cursor() as (_, cur):
        rows = cur.execute(
            """
            SELECT
                p.id,
                p.name,
                p.role,
                p.avatar_path,
                p.created_at,
                p.updated_at,
                (SELECT COUNT(*) FROM person_references r WHERE r.person_id = p.id) AS ref_count,
                (SELECT COUNT(DISTINCT df.photo_id)
                 FROM detected_faces df
                 WHERE df.matched_person_id = p.id) AS photo_count
            FROM people p
            ORDER BY p.name COLLATE NOCASE ASC
            """
        ).fetchall()

        people = []
        for row in rows:
            d = dict(row)
            refs = cur.execute(
                """
                SELECT id, image_path, face_crop_path, det_score, original_filename, created_at
                FROM person_references
                WHERE person_id = ?
                ORDER BY id ASC
                """,
                (d["id"],),
            ).fetchall()
            d["references"] = [dict(r) for r in refs]
            people.append(d)
        return people


def get_person_by_id(person_id: int) -> Optional[Dict[str, Any]]:
    with db_cursor() as (_, cur):
        row = cur.execute(
            """
            SELECT
                p.id,
                p.name,
                p.role,
                p.avatar_path,
                p.created_at,
                p.updated_at,
                (SELECT COUNT(*) FROM person_references r WHERE r.person_id = p.id) AS ref_count,
                (SELECT COUNT(DISTINCT df.photo_id)
                 FROM detected_faces df
                 WHERE df.matched_person_id = p.id) AS photo_count
            FROM people p
            WHERE p.id = ?
            """,
            (person_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        refs = cur.execute(
            """
            SELECT id, image_path, face_crop_path, det_score, original_filename, created_at
            FROM person_references
            WHERE person_id = ?
            ORDER BY id ASC
            """,
            (person_id,),
        ).fetchall()
        d["references"] = [dict(r) for r in refs]
        return d


def get_dashboard_stats() -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        people_count = cur.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        source_folders_count = cur.execute("SELECT COUNT(*) FROM source_folders").fetchone()[0]
        photos_count = cur.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        faces_count = cur.execute("SELECT COUNT(*) FROM detected_faces").fetchone()[0]
        matched_photos_count = cur.execute(
            "SELECT COUNT(DISTINCT photo_id) FROM detected_faces WHERE matched_person_id IS NOT NULL"
        ).fetchone()[0]
        matched_faces_count = cur.execute(
            "SELECT COUNT(*) FROM detected_faces WHERE matched_person_id IS NOT NULL"
        ).fetchone()[0]
        return {
            "people_count": people_count,
            "source_folders_count": source_folders_count,
            "photos_count": photos_count,
            "faces_count": faces_count,
            "matched_photos_count": matched_photos_count,
            "matched_faces_count": matched_faces_count,
            "similarity_threshold": get_similarity_threshold(),
            "last_export_dir": get_setting("last_export_dir", ""),
        }


def cleanup_and_optimize_db(thumbs_dir: Path, faces_dir: Path, face_previews_dir: Path) -> Dict[str, Any]:
    """Remove orphaned cache files (thumbs, face crops, face previews) and run SQLite VACUUM."""
    before_db_bytes = DB_PATH.stat().st_size if DB_PATH.exists() else 0

    with db_cursor() as (_, cur):
        valid_thumbs = {
            r[0] for r in cur.execute("SELECT thumb_path FROM photos WHERE thumb_path IS NOT NULL AND thumb_path != ''").fetchall()
        }
        valid_faces = {
            r[0] for r in cur.execute("SELECT face_crop_path FROM person_references WHERE face_crop_path IS NOT NULL AND face_crop_path != ''").fetchall()
        }
        valid_avatars = {
            r[0] for r in cur.execute("SELECT avatar_path FROM people WHERE avatar_path IS NOT NULL AND avatar_path != ''").fetchall()
        }
        valid_face_files = valid_faces | valid_avatars
        valid_face_ids = {
            int(r[0]) for r in cur.execute("SELECT id FROM detected_faces").fetchall()
        }

    removed_thumbs = 0
    removed_faces = 0
    removed_previews = 0
    freed_cache_bytes = 0

    if thumbs_dir.exists():
        for p in thumbs_dir.iterdir():
            if p.is_file() and p.name not in valid_thumbs:
                try:
                    sz = p.stat().st_size
                    p.unlink()
                    removed_thumbs += 1
                    freed_cache_bytes += sz
                except OSError:
                    pass

    if faces_dir.exists():
        for p in faces_dir.iterdir():
            if p.is_file() and p.name not in valid_face_files:
                try:
                    sz = p.stat().st_size
                    p.unlink()
                    removed_faces += 1
                    freed_cache_bytes += sz
                except OSError:
                    pass

    if face_previews_dir.exists():
        for p in face_previews_dir.iterdir():
            if not p.is_file():
                continue
            # Preview filename pattern: f{face_id}_p{photo_id}.jpg
            keep = False
            stem = p.stem
            if stem.startswith("f") and "_p" in stem:
                fid_part = stem[1 : stem.index("_p")]
                if fid_part.isdigit() and int(fid_part) in valid_face_ids:
                    keep = True
            if not keep:
                try:
                    sz = p.stat().st_size
                    p.unlink()
                    removed_previews += 1
                    freed_cache_bytes += sz
                except OSError:
                    pass

    # Run SQLite PRAGMA optimize + WAL checkpoint + VACUUM outside transaction
    with _db_lock:
        conn = get_connection()
        try:
            conn.isolation_level = None
            conn.execute("PRAGMA optimize;")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            conn.execute("VACUUM;")
        finally:
            conn.close()

    after_db_bytes = DB_PATH.stat().st_size if DB_PATH.exists() else 0
    db_saved_bytes = max(0, before_db_bytes - after_db_bytes)

    return {
        "removed_thumbs": removed_thumbs,
        "removed_faces": removed_faces,
        "removed_previews": removed_previews,
        "freed_cache_mb": round(freed_cache_bytes / (1024 * 1024), 2),
        "db_before_mb": round(before_db_bytes / (1024 * 1024), 1),
        "db_after_mb": round(after_db_bytes / (1024 * 1024), 1),
        "db_saved_mb": round(db_saved_bytes / (1024 * 1024), 2),
    }


def backup_sqlite_to_path(dest_db_path: Path) -> None:
    """Safely snapshot SQLite database (WAL-safe) using sqlite3 online backup API."""
    dest_db_path.parent.mkdir(parents=True, exist_ok=True)
    with _db_lock:
        src = get_connection()
        dst = sqlite3.connect(str(dest_db_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
