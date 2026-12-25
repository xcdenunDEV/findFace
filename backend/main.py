import os
import subprocess
import sys
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import (
    FACES_DIR,
    FRONTEND_DIR,
    MAX_REF_PHOTOS_PER_PERSON,
    REFS_DIR,
    THUMBS_DIR,
)
from .database import (
    db_cursor,
    embedding_to_blob,
    get_dashboard_stats,
    get_person_by_id,
    get_similarity_threshold,
    init_db,
    list_people_with_stats,
    set_setting,
)
from .face_engine import (
    face_engine,
    load_image_bgr,
    recompute_all_matches,
    save_face_crop,
)
from .scanner import scan_manager
from .sorter import execute_sort, preview_sort


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Warm up / download local ONNX models in background so server starts immediately
    def _warmup():
        try:
            face_engine.ensure_models()
        except Exception:
            pass

    threading.Thread(target=_warmup, daemon=True, name="ModelWarmup").start()
    yield


app = FastAPI(
    title="FindFace Local - Sortir Foto Wajah Instansi",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Pydantic Models ---

class ThresholdPayload(BaseModel):
    threshold: float


class PersonUpdatePayload(BaseModel):
    name: str
    role: str = ""


class FolderCreatePayload(BaseModel):
    path: str
    name: Optional[str] = None


class ScanStartPayload(BaseModel):
    folder_id: Optional[int] = None
    force_rescan: bool = False


class OpenPathPayload(BaseModel):
    path: str
    select_file: bool = False


class FaceAssignPayload(BaseModel):
    person_id: Optional[int] = None


class SortPreviewPayload(BaseModel):
    person_ids: Optional[List[int]] = None
    source_folder_id: Optional[int] = None
    use_relative_subpath: bool = False


class SortExecutePayload(BaseModel):
    destination_dir: str
    person_ids: Optional[List[int]] = None
    source_folder_id: Optional[int] = None
    mode: str = "copy"
    use_relative_subpath: bool = False


# --- Helper for Reference Image Processing ---

def _process_and_store_references(
    person_id: int,
    files_data: List[tuple],  # List of (original_filename, raw_bytes)
) -> Dict[str, Any]:
    face_engine.ensure_models()
    added: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []

    for orig_name, raw_bytes in files_data:
        safe_ext = Path(orig_name or "photo.jpg").suffix.lower()
        if safe_ext not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
            safe_ext = ".jpg"

        try:
            bgr, _, _ = load_image_bgr(raw_bytes)
            face_info, total_detected = face_engine.extract_primary_reference_face(bgr)
            if face_info is None:
                failed.append(
                    {
                        "filename": orig_name or "foto",
                        "reason": "Wajah tidak terdeteksi. Gunakan foto yang lebih jelas dan menghadap kamera.",
                    }
                )
                continue

            uid = uuid.uuid4().hex[:12]
            ref_filename = f"p{person_id}_{uid}{safe_ext}"
            ref_dest = REFS_DIR / ref_filename
            ref_dest.write_bytes(raw_bytes)

            crop_filename = f"crop_p{person_id}_{uid}.jpg"
            crop_dest = FACES_DIR / crop_filename
            save_face_crop(bgr, face_info["bbox_px"], crop_dest)

            blob, dim = embedding_to_blob(face_info["embedding"])
            with db_cursor() as (_, cur):
                cur.execute(
                    """
                    INSERT INTO person_references (
                        person_id, image_path, face_crop_path, embedding, embedding_dim,
                        det_score, original_filename
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        person_id,
                        ref_filename,
                        crop_filename,
                        blob,
                        dim,
                        float(face_info["score"]),
                        orig_name or ref_filename,
                    ),
                )
                ref_id = cur.lastrowid

            added.append(
                {
                    "id": ref_id,
                    "filename": orig_name,
                    "face_crop_path": crop_filename,
                    "det_score": round(float(face_info["score"]), 3),
                    "total_faces_in_ref": total_detected,
                }
            )
        except Exception as e:
            failed.append({"filename": orig_name or "foto", "reason": str(e)})

    # Ensure person has an avatar_path pointing to the first available face crop
    with db_cursor() as (_, cur):
        row = cur.execute("SELECT avatar_path FROM people WHERE id = ?", (person_id,)).fetchone()
        if row and (not row["avatar_path"] or not (FACES_DIR / row["avatar_path"]).exists()):
            first_ref = cur.execute(
                "SELECT face_crop_path FROM person_references WHERE person_id = ? ORDER BY id ASC LIMIT 1",
                (person_id,),
            ).fetchone()
            if first_ref:
                cur.execute(
                    "UPDATE people SET avatar_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (first_ref["face_crop_path"], person_id),
                )

    return {"added": added, "failed": failed}


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass


# --- System & Status Endpoints ---

@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    return {
        "stats": get_dashboard_stats(),
        "models": face_engine.status,
        "scan": scan_manager.get_status(),
    }


@app.post("/api/models/init")
def api_init_models() -> Dict[str, Any]:
    try:
        face_engine.ensure_models()
        return {"ok": True, "models": face_engine.status}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/settings/threshold")
def api_update_threshold(payload: ThresholdPayload) -> Dict[str, Any]:
    th = max(0.20, min(0.85, float(payload.threshold)))
    set_setting("similarity_threshold", f"{th:.2f}")
    rematch = recompute_all_matches(th)
    return {
        "threshold": th,
        "rematch": rematch,
        "stats": get_dashboard_stats(),
    }


@app.post("/api/system/pick-folder")
def api_pick_folder(title: str = Query("Pilih Folder")) -> Dict[str, Any]:
    """Open a native Windows folder selection dialog so localhost users can pick folders easily."""
    # Use a short helper subprocess via Python tkinter (most reliable & modern on Windows)
    tk_script = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.attributes('-topmost', True)\n"
        f"path = filedialog.askdirectory(title={title!r})\n"
        "print(path or '')\n"
    )
    try:
        res = subprocess.run(
            [sys.executable, "-c", tk_script],
            capture_output=True,
            text=True,
            timeout=180,
        )
        selected = (res.stdout or "").strip()
        if selected:
            return {"path": str(Path(selected)), "cancelled": False}
        if res.returncode == 0:
            return {"path": "", "cancelled": True}
    except Exception:
        pass

    # Fallback: PowerShell FolderBrowserDialog
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$f.Description = 'Pilih Folder'; "
        "$f.ShowNewFolderButton = $true; "
        "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=180,
        )
        selected = (res.stdout or "").strip()
        return {"path": selected, "cancelled": not bool(selected)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal membuka dialog folder: {e}")


@app.post("/api/system/open-path")
def api_open_path(payload: OpenPathPayload) -> Dict[str, Any]:
    target = Path(payload.path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Folder atau file tidak ditemukan di komputer ini.")
    try:
        if payload.select_file and target.is_file():
            subprocess.Popen(["explorer", f"/select,{target}"])
        else:
            folder_to_open = target if target.is_dir() else target.parent
            os.startfile(str(folder_to_open))  # type: ignore[attr-defined]
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal membuka Explorer: {e}")


# --- People Endpoints ---

@app.get("/api/people")
def api_list_people() -> Dict[str, Any]:
    return {"people": list_people_with_stats()}


@app.post("/api/people")
async def api_create_person(
    name: str = Form(...),
    role: str = Form(""),
    files: List[UploadFile] = File(...),
) -> Dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Nama orang wajib diisi.")
    if not files or len(files) < 1:
        raise HTTPException(status_code=400, detail="Minimal upload 1 foto bahan wajah.")
    if len(files) > MAX_REF_PHOTOS_PER_PERSON:
        raise HTTPException(
            status_code=400,
            detail=f"Maksimal {MAX_REF_PHOTOS_PER_PERSON} foto bahan per orang.",
        )

    files_data = []
    for f in files:
        content = await f.read()
        if content:
            files_data.append((f.filename or "foto.jpg", content))

    if not files_data:
        raise HTTPException(status_code=400, detail="File foto tidak valid atau kosong.")

    # Create person record temporarily; rollback if 0 valid faces found
    with db_cursor() as (_, cur):
        cur.execute(
            "INSERT INTO people (name, role) VALUES (?, ?)",
            (clean_name, role.strip()),
        )
        person_id = int(cur.lastrowid)

    result = _process_and_store_references(person_id, files_data)
    if not result["added"]:
        with db_cursor() as (_, cur):
            cur.execute("DELETE FROM people WHERE id = ?", (person_id,))
        reasons = "; ".join(f"{x['filename']}: {x['reason']}" for x in result["failed"])
        raise HTTPException(
            status_code=400,
            detail=f"Tidak ada wajah yang berhasil dideteksi dari foto bahan. ({reasons})",
        )

    rematch = recompute_all_matches()
    person = get_person_by_id(person_id)
    return {
        "person": person,
        "added": result["added"],
        "failed": result["failed"],
        "rematch": rematch,
    }


@app.put("/api/people/{person_id}")
def api_update_person(person_id: int, payload: PersonUpdatePayload) -> Dict[str, Any]:
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Nama orang tidak boleh kosong.")
    with db_cursor() as (_, cur):
        cur.execute(
            "UPDATE people SET name = ?, role = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (clean_name, payload.role.strip(), person_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Orang tidak ditemukan.")
    return {"person": get_person_by_id(person_id)}


@app.post("/api/people/{person_id}/references")
async def api_add_person_references(
    person_id: int,
    files: List[UploadFile] = File(...),
) -> Dict[str, Any]:
    person = get_person_by_id(person_id)
    if not person:
        raise HTTPException(status_code=404, detail="Orang tidak ditemukan.")

    current_cnt = int(person["ref_count"])
    remaining_slots = MAX_REF_PHOTOS_PER_PERSON - current_cnt
    if remaining_slots <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"Sudah mencapai batas maksimal {MAX_REF_PHOTOS_PER_PERSON} foto bahan.",
        )

    files_to_use = files[:remaining_slots]
    files_data = []
    for f in files_to_use:
        content = await f.read()
        if content:
            files_data.append((f.filename or "foto.jpg", content))

    result = _process_and_store_references(person_id, files_data)
    if not result["added"]:
        reasons = "; ".join(f"{x['filename']}: {x['reason']}" for x in result["failed"])
        raise HTTPException(status_code=400, detail=f"Wajah tidak terdeteksi: {reasons}")

    rematch = recompute_all_matches()
    return {
        "person": get_person_by_id(person_id),
        "added": result["added"],
        "failed": result["failed"],
        "rematch": rematch,
    }


@app.put("/api/people/{person_id}/references/{ref_id}")
async def api_replace_person_reference(
    person_id: int,
    ref_id: int,
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        row = cur.execute(
            "SELECT id, image_path, face_crop_path, original_filename FROM person_references WHERE id = ? AND person_id = ?",
            (ref_id, person_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Foto bahan tidak ditemukan.")
        old_image = row["image_path"]
        old_crop = row["face_crop_path"]
        orig_name = row["original_filename"] or file.filename or "cropped.jpg"

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File hasil crop kosong.")

    face_engine.ensure_models()
    try:
        bgr, _, _ = load_image_bgr(raw_bytes)
        face_info, _ = face_engine.extract_primary_reference_face(bgr)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Gagal memproses gambar: {e}")

    if face_info is None:
        raise HTTPException(
            status_code=400,
            detail="Wajah tidak terdeteksi pada area hasil crop. Perluas sedikit area crop hingga mencakup seluruh wajah.",
        )

    uid = uuid.uuid4().hex[:12]
    new_ref_filename = f"p{person_id}_{uid}.jpg"
    (REFS_DIR / new_ref_filename).write_bytes(raw_bytes)

    new_crop_filename = f"crop_p{person_id}_{uid}.jpg"
    save_face_crop(bgr, face_info["bbox_px"], FACES_DIR / new_crop_filename)

    blob, dim = embedding_to_blob(face_info["embedding"])
    with db_cursor() as (_, cur):
        cur.execute(
            """
            UPDATE person_references
            SET image_path = ?, face_crop_path = ?, embedding = ?, embedding_dim = ?,
                det_score = ?, original_filename = ?
            WHERE id = ? AND person_id = ?
            """,
            (
                new_ref_filename,
                new_crop_filename,
                blob,
                dim,
                float(face_info["score"]),
                orig_name,
                ref_id,
                person_id,
            ),
        )
        person_row = cur.execute(
            "SELECT avatar_path FROM people WHERE id = ?", (person_id,)
        ).fetchone()
        if person_row and (person_row["avatar_path"] == old_crop or not person_row["avatar_path"]):
            cur.execute(
                "UPDATE people SET avatar_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (new_crop_filename, person_id),
            )
        else:
            cur.execute(
                "UPDATE people SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (person_id,),
            )

    _safe_unlink(REFS_DIR / old_image)
    if old_crop:
        _safe_unlink(FACES_DIR / old_crop)

    rematch = recompute_all_matches()
    return {"person": get_person_by_id(person_id), "rematch": rematch}


@app.delete("/api/people/{person_id}/references/{ref_id}")
def api_delete_person_reference(person_id: int, ref_id: int) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        cnt = cur.execute(
            "SELECT COUNT(*) FROM person_references WHERE person_id = ?", (person_id,)
        ).fetchone()[0]
        if cnt <= 1:
            raise HTTPException(
                status_code=400,
                detail="Minimal harus tersisa 1 foto bahan. Hapus profil orang jika ingin menghapus seluruhnya.",
            )
        row = cur.execute(
            "SELECT image_path, face_crop_path FROM person_references WHERE id = ? AND person_id = ?",
            (ref_id, person_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Foto bahan tidak ditemukan.")

        cur.execute("DELETE FROM person_references WHERE id = ?", (ref_id,))
        _safe_unlink(REFS_DIR / row["image_path"])
        if row["face_crop_path"]:
            _safe_unlink(FACES_DIR / row["face_crop_path"])

        # Refresh avatar if deleted ref was current avatar
        first_ref = cur.execute(
            "SELECT face_crop_path FROM person_references WHERE person_id = ? ORDER BY id ASC LIMIT 1",
            (person_id,),
        ).fetchone()
        if first_ref:
            cur.execute(
                "UPDATE people SET avatar_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (first_ref["face_crop_path"], person_id),
            )

    rematch = recompute_all_matches()
    return {"person": get_person_by_id(person_id), "rematch": rematch}


@app.delete("/api/people/{person_id}")
def api_delete_person(person_id: int) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        refs = cur.execute(
            "SELECT image_path, face_crop_path FROM person_references WHERE person_id = ?",
            (person_id,),
        ).fetchall()
        cur.execute("DELETE FROM people WHERE id = ?", (person_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Orang tidak ditemukan.")

    for r in refs:
        _safe_unlink(REFS_DIR / r["image_path"])
        if r["face_crop_path"]:
            _safe_unlink(FACES_DIR / r["face_crop_path"])

    rematch = recompute_all_matches()
    return {"ok": True, "rematch": rematch}


# --- Source Folders & Scanning Endpoints ---

@app.get("/api/folders")
def api_list_folders() -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        rows = cur.execute(
            """
            SELECT
                sf.id,
                sf.path,
                sf.name,
                sf.last_scanned_at,
                sf.photo_count,
                sf.face_count,
                sf.created_at,
                (SELECT COUNT(DISTINCT p.id)
                 FROM photos p
                 JOIN detected_faces df ON df.photo_id = p.id
                 WHERE p.source_folder_id = sf.id AND df.matched_person_id IS NOT NULL) AS matched_photo_count
            FROM source_folders sf
            ORDER BY sf.created_at DESC
            """
        ).fetchall()
    folders = []
    for r in rows:
        d = dict(r)
        d["exists"] = Path(d["path"]).exists()
        folders.append(d)
    return {"folders": folders}


@app.post("/api/folders")
def api_add_folder(payload: FolderCreatePayload) -> Dict[str, Any]:
    raw_path = (payload.path or "").strip().strip('"')
    if not raw_path:
        raise HTTPException(status_code=400, detail="Path folder wajib diisi.")
    p = Path(raw_path)
    if not p.exists() or not p.is_dir():
        raise HTTPException(status_code=400, detail=f"Folder tidak ditemukan: {raw_path}")

    resolved = str(p.resolve())
    folder_name = (payload.name or p.name or resolved).strip()

    with db_cursor() as (_, cur):
        existing = cur.execute(
            "SELECT id, path, name, last_scanned_at, photo_count, face_count FROM source_folders WHERE LOWER(path) = LOWER(?)",
            (resolved,),
        ).fetchone()
        if existing:
            return {"folder": dict(existing), "already_exists": True}

        cur.execute(
            "INSERT INTO source_folders (path, name) VALUES (?, ?)",
            (resolved, folder_name),
        )
        fid = int(cur.lastrowid)
        row = cur.execute("SELECT * FROM source_folders WHERE id = ?", (fid,)).fetchone()
    return {"folder": dict(row), "already_exists": False}


@app.delete("/api/folders/{folder_id}")
def api_delete_folder(folder_id: int) -> Dict[str, Any]:
    if scan_manager.get_status()["running"]:
        raise HTTPException(status_code=409, detail="Hentikan pemindaian terlebih dahulu sebelum menghapus folder.")
    with db_cursor() as (_, cur):
        thumbs = cur.execute(
            "SELECT thumb_path FROM photos WHERE source_folder_id = ?", (folder_id,)
        ).fetchall()
        cur.execute("DELETE FROM source_folders WHERE id = ?", (folder_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Folder sumber tidak ditemukan.")
    for t in thumbs:
        if t["thumb_path"]:
            _safe_unlink(THUMBS_DIR / t["thumb_path"])
    return {"ok": True}


@app.post("/api/scan/start")
def api_scan_start(payload: ScanStartPayload) -> Dict[str, Any]:
    try:
        status = scan_manager.start_scan(
            folder_id=payload.folder_id,
            force_rescan=payload.force_rescan,
        )
        return {"scan": status}
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/scan/status")
def api_scan_status() -> Dict[str, Any]:
    return {"scan": scan_manager.get_status()}


@app.post("/api/scan/cancel")
def api_scan_cancel() -> Dict[str, Any]:
    cancelled = scan_manager.cancel()
    return {"cancelled": cancelled, "scan": scan_manager.get_status()}


@app.post("/api/scan/rematch")
def api_scan_rematch() -> Dict[str, Any]:
    res = recompute_all_matches()
    return {"rematch": res, "stats": get_dashboard_stats()}


# --- Gallery & Photo Endpoints ---

@app.get("/api/photos")
def api_list_photos(
    person_ids: Optional[str] = Query(None, description="Comma-separated person IDs"),
    match_mode: str = Query("any", description="'any' or 'all' when multiple person_ids given"),
    source_folder_id: Optional[int] = Query(None),
    parent_folder: Optional[str] = Query(None),
    matched_only: bool = Query(False),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(60, ge=1, le=200),
) -> Dict[str, Any]:
    parsed_pids: List[int] = []
    if person_ids:
        for tok in person_ids.split(","):
            tok = tok.strip()
            if tok.isdigit():
                parsed_pids.append(int(tok))

    where_clauses: List[str] = ["1=1"]
    params: List[Any] = []

    if source_folder_id is not None:
        where_clauses.append("p.source_folder_id = ?")
        params.append(source_folder_id)

    if parent_folder:
        where_clauses.append("p.parent_folder_name = ?")
        params.append(parent_folder)

    if search and search.strip():
        q = f"%{search.strip()}%"
        where_clauses.append(
            "(p.filename LIKE ? OR p.parent_folder_name LIKE ? OR p.relative_folder LIKE ?)"
        )
        params.extend([q, q, q])

    if parsed_pids:
        if match_mode == "all" and len(parsed_pids) > 1:
            for pid in parsed_pids:
                where_clauses.append(
                    "EXISTS (SELECT 1 FROM detected_faces dfx WHERE dfx.photo_id = p.id AND dfx.matched_person_id = ?)"
                )
                params.append(pid)
        else:
            placeholders = ",".join("?" for _ in parsed_pids)
            where_clauses.append(
                f"EXISTS (SELECT 1 FROM detected_faces dfx WHERE dfx.photo_id = p.id AND dfx.matched_person_id IN ({placeholders}))"
            )
            params.extend(parsed_pids)
    elif matched_only:
        where_clauses.append(
            "EXISTS (SELECT 1 FROM detected_faces dfx WHERE dfx.photo_id = p.id AND dfx.matched_person_id IS NOT NULL)"
        )

    where_sql = " AND ".join(where_clauses)
    offset = (page - 1) * page_size

    with db_cursor() as (_, cur):
        total = cur.execute(
            f"SELECT COUNT(*) FROM photos p WHERE {where_sql}",
            params,
        ).fetchone()[0]

        rows = cur.execute(
            f"""
            SELECT
                p.id,
                p.source_folder_id,
                p.file_path,
                p.filename,
                p.parent_folder_name,
                p.relative_folder,
                p.width,
                p.height,
                p.thumb_path,
                p.face_count,
                p.file_mtime
            FROM photos p
            WHERE {where_sql}
            ORDER BY p.parent_folder_name COLLATE NOCASE ASC, p.filename COLLATE NOCASE ASC
            LIMIT ? OFFSET ?
            """,
            params + [page_size, offset],
        ).fetchall()

        photo_ids = [int(r["id"]) for r in rows]
        faces_by_photo: Dict[int, List[Dict[str, Any]]] = {}
        if photo_ids:
            ph_placeholders = ",".join("?" for _ in photo_ids)
            face_rows = cur.execute(
                f"""
                SELECT
                    df.id,
                    df.photo_id,
                    df.matched_person_id,
                    df.similarity,
                    pe.name AS person_name,
                    pe.avatar_path
                FROM detected_faces df
                LEFT JOIN people pe ON pe.id = df.matched_person_id
                WHERE df.photo_id IN ({ph_placeholders}) AND df.matched_person_id IS NOT NULL
                ORDER BY df.similarity DESC
                """,
                photo_ids,
            ).fetchall()
            for fr in face_rows:
                pid_photo = int(fr["photo_id"])
                lst = faces_by_photo.setdefault(pid_photo, [])
                # Avoid duplicate person badges on the same card
                if not any(x["person_id"] == fr["matched_person_id"] for x in lst):
                    lst.append(
                        {
                            "face_id": int(fr["id"]),
                            "person_id": int(fr["matched_person_id"]),
                            "person_name": fr["person_name"],
                            "avatar_path": fr["avatar_path"],
                            "similarity": round(float(fr["similarity"]), 3),
                        }
                    )

        # Available parent folders within current person/source filters (excluding parent_folder filter itself)
        pf_where = [c for c in where_clauses if c != "p.parent_folder_name = ?"]
        pf_params = []
        param_idx = 0
        for c in where_clauses:
            q_cnt = c.count("?")
            if c != "p.parent_folder_name = ?":
                pf_params.extend(params[param_idx : param_idx + q_cnt])
            param_idx += q_cnt

        folder_facets = cur.execute(
            f"""
            SELECT p.parent_folder_name AS name, COUNT(*) AS count
            FROM photos p
            WHERE {' AND '.join(pf_where)}
            GROUP BY p.parent_folder_name
            ORDER BY p.parent_folder_name COLLATE NOCASE ASC
            """,
            pf_params,
        ).fetchall()

    photos = []
    for r in rows:
        d = dict(r)
        d["matched_people"] = faces_by_photo.get(int(d["id"]), [])
        photos.append(d)

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "photos": photos,
        "parent_folders": [dict(f) for f in folder_facets],
    }


@app.get("/api/photos/{photo_id}")
def api_photo_detail(photo_id: int) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        row = cur.execute(
            """
            SELECT p.*, sf.name AS source_folder_name, sf.path AS source_folder_path
            FROM photos p
            LEFT JOIN source_folders sf ON sf.id = p.source_folder_id
            WHERE p.id = ?
            """,
            (photo_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

        faces = cur.execute(
            """
            SELECT
                df.id,
                df.bbox_x, df.bbox_y, df.bbox_w, df.bbox_h,
                df.det_score,
                df.matched_person_id,
                df.similarity,
                df.manual_person_id,
                pe.name AS person_name,
                pe.role AS person_role,
                pe.avatar_path
            FROM detected_faces df
            LEFT JOIN people pe ON pe.id = df.matched_person_id
            WHERE df.photo_id = ?
            ORDER BY df.matched_person_id IS NULL ASC, df.similarity DESC
            """,
            (photo_id,),
        ).fetchall()

    d = dict(row)
    d["file_exists"] = Path(d["file_path"]).exists()
    d["faces"] = [dict(f) for f in faces]
    return {"photo": d}


@app.get("/api/photos/{photo_id}/image")
def api_photo_image(photo_id: int):
    with db_cursor() as (_, cur):
        row = cur.execute("SELECT file_path, thumb_path FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")
    orig = Path(row["file_path"])
    if orig.exists():
        return FileResponse(str(orig))
    if row["thumb_path"] and (THUMBS_DIR / row["thumb_path"]).exists():
        return FileResponse(str(THUMBS_DIR / row["thumb_path"]))
    raise HTTPException(status_code=404, detail="File foto asli tidak ditemukan di disk.")


@app.post("/api/faces/{face_id}/reject")
def api_reject_face_match(face_id: int) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        row = cur.execute(
            "SELECT photo_id, matched_person_id FROM detected_faces WHERE id = ?",
            (face_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")
        pid = row["matched_person_id"]
        if pid is not None:
            cur.execute(
                "INSERT OR IGNORE INTO rejected_matches (face_id, person_id) VALUES (?, ?)",
                (face_id, int(pid)),
            )
        cur.execute(
            "UPDATE detected_faces SET manual_person_id = NULL, matched_person_id = NULL, similarity = 0.0 WHERE id = ?",
            (face_id,),
        )
        photo_id = int(row["photo_id"])

    recompute_all_matches()
    return api_photo_detail(photo_id)


@app.post("/api/faces/{face_id}/assign")
def api_assign_face(face_id: int, payload: FaceAssignPayload) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        row = cur.execute("SELECT photo_id FROM detected_faces WHERE id = ?", (face_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")
        photo_id = int(row["photo_id"])

        if payload.person_id is None:
            cur.execute(
                "UPDATE detected_faces SET manual_person_id = NULL WHERE id = ?",
                (face_id,),
            )
        else:
            person_exists = cur.execute(
                "SELECT 1 FROM people WHERE id = ?", (payload.person_id,)
            ).fetchone()
            if not person_exists:
                raise HTTPException(status_code=404, detail="Orang tidak ditemukan.")
            # Clear any previous rejection for this (face, person) pair
            cur.execute(
                "DELETE FROM rejected_matches WHERE face_id = ? AND person_id = ?",
                (face_id, payload.person_id),
            )
            cur.execute(
                "UPDATE detected_faces SET manual_person_id = ?, matched_person_id = ?, similarity = 1.0 WHERE id = ?",
                (payload.person_id, payload.person_id, face_id),
            )

    recompute_all_matches()
    return api_photo_detail(photo_id)


# --- Folder Sorting / Export Endpoints ---

@app.post("/api/sort/preview")
def api_sort_preview(payload: SortPreviewPayload) -> Dict[str, Any]:
    return preview_sort(
        person_ids=payload.person_ids,
        source_folder_id=payload.source_folder_id,
        use_relative_subpath=payload.use_relative_subpath,
    )


@app.post("/api/sort/execute")
def api_sort_execute(payload: SortExecutePayload) -> Dict[str, Any]:
    try:
        return execute_sort(
            destination_dir=payload.destination_dir,
            person_ids=payload.person_ids,
            source_folder_id=payload.source_folder_id,
            mode=payload.mode,
            use_relative_subpath=payload.use_relative_subpath,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal melakukan sorting: {e}")


@app.get("/api/sort/history")
def api_sort_history() -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        rows = cur.execute(
            "SELECT * FROM export_history ORDER BY id DESC LIMIT 20"
        ).fetchall()
    return {"history": [dict(r) for r in rows]}


# --- Static Media & SPA Frontend ---

app.mount("/media/thumbs", StaticFiles(directory=str(THUMBS_DIR)), name="thumbs")
app.mount("/media/faces", StaticFiles(directory=str(FACES_DIR)), name="faces")
app.mount("/media/references", StaticFiles(directory=str(REFS_DIR)), name="references")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend_static")


@app.get("/")
def serve_index():
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        return JSONResponse({"message": "Frontend belum dibangun."})
    return FileResponse(str(index_path))
