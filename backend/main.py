import json
import mimetypes
import os
import platform
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import (
    BASE_DIR,
    DATA_DIR,
    DB_PATH,
    FACE_PREVIEWS_DIR,
    FACES_DIR,
    FRONTEND_DIR,
    HOST,
    MAX_REF_PHOTOS_PER_PERSON,
    MODELS_DIR,
    PORT,
    REFS_DIR,
    THUMBS_DIR,
)
from .database import (
    backup_sqlite_to_path,
    cleanup_and_optimize_db,
    db_cursor,
    embedding_to_blob,
    get_curation_stats,
    get_dashboard_stats,
    get_person_by_id,
    get_setting,
    get_similarity_threshold,
    init_db,
    list_people_with_stats,
    set_setting,
)
from .curation_engine import (
    ISSUE_LABELS,
    curation_analyzer,
    curation_sort_manager,
    delete_curation_items_to_recycle_bin,
    get_quality_settings,
    preview_curation_sort,
    recompute_all_classifications,
    save_quality_settings,
)
from .face_engine import (
    face_engine,
    load_image_bgr,
    recompute_all_matches,
    save_face_crop,
    save_reference_face_region,
)
from .scanner import scan_manager
from .sorter import execute_sort, preview_sort, sort_manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Warm up local ONNX models and run incremental auto-scan on startup
    def _warmup_and_autoscan():
        try:
            face_engine.ensure_models()
        except Exception as e:
            print(f"[Startup] Gagal memuat model AI: {e}")
            return

        # Automatically trigger incremental scan for registered folders (skips already-cached photos)
        try:
            auto_scan_enabled = get_setting("auto_scan_on_startup", "1") != "0"
            if not auto_scan_enabled:
                print("[AutoScan] Pindai otomatis saat startup dinonaktifkan di Pengaturan.")
                return
            with db_cursor() as (_, cur):
                rows = cur.execute("SELECT id, path, name FROM source_folders").fetchall()
            if not rows:
                return
            available = [r for r in rows if Path(r["path"]).exists()]
            if not available:
                print("[AutoScan] Folder sumber terdaftar belum tersedia di disk (misal Google Drive belum aktif); pemindaian otomatis dilewati.")
                return
            if not scan_manager.get_status()["running"]:
                print(f"[AutoScan] Memulai pemindaian otomatis (cache cerdas) untuk {len(available)} folder sumber...")
                scan_manager.start_scan(folder_id=None, force_rescan=False)
        except Exception as e:
            print(f"[AutoScan] Gagal memulai pemindaian otomatis: {e}")

    threading.Thread(target=_warmup_and_autoscan, daemon=True, name="ModelWarmupAutoScan").start()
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


class ModelSwitchPayload(BaseModel):
    profile_id: str
    auto_rescan: bool = False


class PreferencesPayload(BaseModel):
    auto_scan_on_startup: Optional[bool] = None
    allow_lan_access: Optional[bool] = None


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


class CopyImagePayload(BaseModel):
    path: str


class FaceAssignPayload(BaseModel):
    person_id: Optional[int] = None
    add_as_reference: bool = False


class FaceRegisterPayload(BaseModel):
    name: str


class FaceAddReferencePayload(BaseModel):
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


class CurationAnalyzePayload(BaseModel):
    folder_id: Optional[int] = None
    force_rescan: bool = False


class CurationSettingsPayload(BaseModel):
    preset: Optional[str] = None
    thresholds: Optional[Dict[str, Any]] = None


class CurationMarkPayload(BaseModel):
    item_ids: List[int]
    manual_status: Optional[str] = None  # 'keep' | 'reject' | None


class CurationDeletePayload(BaseModel):
    item_ids: List[int]
    confirm: bool = False


class CurationSortPreviewPayload(BaseModel):
    scope: str = "unusable"
    structure: str = "by_category"
    item_ids: Optional[List[int]] = None
    source_folder_id: Optional[int] = None
    media_type: str = "all"
    preserve_subfolders: bool = True


class CurationSortExecutePayload(BaseModel):
    destination_dir: str
    scope: str = "unusable"
    structure: str = "by_category"
    mode: str = "copy"
    item_ids: Optional[List[int]] = None
    source_folder_id: Optional[int] = None
    media_type: str = "all"
    preserve_subfolders: bool = True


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


_preview_crop_lock = threading.Lock()


def _load_photo_bgr_for_face(file_path: str, thumb_path: Optional[str]):
    orig = Path(file_path)
    if orig.exists():
        return load_image_bgr(orig)
    if thumb_path and (THUMBS_DIR / thumb_path).exists():
        return load_image_bgr(THUMBS_DIR / thumb_path)
    raise HTTPException(
        status_code=404,
        detail="File foto sumber tidak ditemukan di disk untuk memotong wajah.",
    )


def _store_detected_face_as_reference(person_id: int, face_row: Any, photo_row: Any) -> Dict[str, Any]:
    bgr, img_w, img_h = _load_photo_bgr_for_face(photo_row["file_path"], photo_row["thumb_path"])
    bbox_px = (
        float(face_row["bbox_x"]) * img_w,
        float(face_row["bbox_y"]) * img_h,
        float(face_row["bbox_w"]) * img_w,
        float(face_row["bbox_h"]) * img_h,
    )

    uid = uuid.uuid4().hex[:12]
    ref_filename = f"p{person_id}_{uid}.jpg"
    ref_dest = REFS_DIR / ref_filename
    save_reference_face_region(bgr, bbox_px, ref_dest)

    crop_filename = f"crop_p{person_id}_{uid}.jpg"
    crop_dest = FACES_DIR / crop_filename
    save_face_crop(bgr, bbox_px, crop_dest)

    orig_name = photo_row["filename"] or ref_filename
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
                face_row["embedding"],
                int(face_row["embedding_dim"]),
                float(face_row["det_score"] or 0.0),
                orig_name,
            ),
        )
        ref_id = int(cur.lastrowid)

        p_row = cur.execute("SELECT avatar_path FROM people WHERE id = ?", (person_id,)).fetchone()
        if p_row and (not p_row["avatar_path"] or not (FACES_DIR / p_row["avatar_path"]).exists()):
            cur.execute(
                "UPDATE people SET avatar_path = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (crop_filename, person_id),
            )
        else:
            cur.execute(
                "UPDATE people SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (person_id,),
            )

    return {
        "id": ref_id,
        "image_path": ref_filename,
        "face_crop_path": crop_filename,
    }


# --- System & Status Endpoints ---

SERVER_STARTED_AT = time.time()
SERVER_STARTED_ISO = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _detect_lan_ips() -> List[str]:
    ips: List[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127.") and not primary.startswith("169.254."):
                ips.append(primary)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = info[4][0]
            if addr and not addr.startswith("127.") and not addr.startswith("169.254.") and addr not in ips:
                ips.append(addr)
    except OSError:
        pass
    return ips


def _get_server_info() -> Dict[str, Any]:
    db_bytes = DB_PATH.stat().st_size if DB_PATH.exists() else 0
    models_bytes = 0
    if MODELS_DIR.exists():
        for f in MODELS_DIR.glob("*.onnx"):
            try:
                models_bytes += f.stat().st_size
            except OSError:
                pass
    bound_host = os.environ.get("FINDFACE_BOUND_HOST", HOST)
    allow_lan_setting = get_setting("allow_lan_access", "0") == "1"
    lan_active = bound_host == "0.0.0.0"
    lan_ips = _detect_lan_ips()
    lan_urls = [f"http://{ip}:{PORT}" for ip in lan_ips]
    firewall_cmd = (
        f'New-NetFirewallRule -DisplayName "FindFace Lokal LAN ({PORT})" '
        f"-Direction Inbound -Protocol TCP -LocalPort {PORT} -Action Allow"
    )
    return {
        "online": True,
        "host": bound_host,
        "port": PORT,
        "url": f"http://127.0.0.1:{PORT}",
        "allow_lan_access": allow_lan_setting,
        "lan_active": lan_active,
        "lan_needs_restart": allow_lan_setting != lan_active,
        "lan_ips": lan_ips,
        "lan_urls": lan_urls,
        "firewall_command": firewall_cmd,
        "pid": os.getpid(),
        "started_at": SERVER_STARTED_ISO,
        "uptime_seconds": max(0, int(time.time() - SERVER_STARTED_AT)),
        "python_version": platform.python_version(),
        "supervised": os.environ.get("FINDFACE_SUPERVISED") == "1",
        "db_size_mb": round(db_bytes / (1024 * 1024), 1),
        "models_size_mb": round(models_bytes / (1024 * 1024), 1),
    }


@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    return {
        "stats": get_dashboard_stats(),
        "models": face_engine.status,
        "scan": scan_manager.get_status(),
        "sort": sort_manager.get_status(),
        "curation_analyze": curation_analyzer.get_status(),
        "curation_sort": curation_sort_manager.get_status(),
        "server": _get_server_info(),
    }


@app.get("/api/system/server")
def api_system_server() -> Dict[str, Any]:
    return {"server": _get_server_info()}


@app.post("/api/system/restart")
def api_system_restart() -> Dict[str, Any]:
    if scan_manager.get_status()["running"]:
        raise HTTPException(status_code=409, detail="Hentikan pemindaian terlebih dahulu sebelum restart server.")
    if sort_manager.get_status()["running"] or curation_analyzer.get_status()["running"] or curation_sort_manager.get_status()["running"]:
        raise HTTPException(status_code=409, detail="Hentikan proses sortir atau analisis kurasi terlebih dahulu sebelum restart server.")
    if face_engine.status.get("switching"):
        raise HTTPException(status_code=409, detail="Tunggu pergantian model AI selesai sebelum restart server.")

    def _do_restart() -> None:
        time.sleep(0.4)
        if os.environ.get("FINDFACE_SUPERVISED") == "1":
            # start.bat catches exit code 42 and restarts cleanly in the same console window
            os._exit(42)
        else:
            # Spawn a detached helper that waits for port to release, then starts run.py --no-browser
            run_script = str(BASE_DIR / "run.py")
            helper_code = (
                "import subprocess, sys, time; "
                "time.sleep(1.3); "
                f"subprocess.Popen([sys.executable, {run_script!r}, '--no-browser'], cwd={str(BASE_DIR)!r})"
            )
            creationflags = 0
            if os.name == "nt":
                creationflags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
            subprocess.Popen(
                [sys.executable, "-c", helper_code],
                cwd=str(BASE_DIR),
                creationflags=creationflags,
                close_fds=True,
            )
            os._exit(0)

    threading.Thread(target=_do_restart, daemon=True, name="ServerRestart").start()
    return {"ok": True, "pid": os.getpid(), "message": "Server sedang dimulai ulang..."}


@app.post("/api/system/shutdown")
def api_system_shutdown() -> Dict[str, Any]:
    if (
        scan_manager.get_status()["running"]
        or sort_manager.get_status()["running"]
        or curation_analyzer.get_status()["running"]
        or curation_sort_manager.get_status()["running"]
    ):
        raise HTTPException(status_code=409, detail="Hentikan pemindaian, sortir, atau analisis kurasi terlebih dahulu sebelum mematikan server.")

    def _do_shutdown() -> None:
        time.sleep(0.4)
        os._exit(0)

    threading.Thread(target=_do_shutdown, daemon=True, name="ServerShutdown").start()
    return {"ok": True, "message": "Server sedang dimatikan..."}


@app.post("/api/system/open-app-dir")
def api_open_app_dir(target: str = Query("data")) -> Dict[str, Any]:
    mapping = {
        "data": DATA_DIR,
        "models": MODELS_DIR,
        "root": BASE_DIR,
    }
    folder = mapping.get(target)
    if not folder or not folder.exists():
        raise HTTPException(status_code=404, detail="Folder tidak ditemukan.")
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
        return {"ok": True, "path": str(folder)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal membuka Explorer: {e}")


@app.post("/api/system/optimize")
def api_system_optimize() -> Dict[str, Any]:
    if (
        scan_manager.get_status()["running"]
        or sort_manager.get_status()["running"]
        or curation_analyzer.get_status()["running"]
        or curation_sort_manager.get_status()["running"]
    ):
        raise HTTPException(
            status_code=409,
            detail="Hentikan pemindaian, sortir, atau analisis kurasi terlebih dahulu sebelum optimasi database.",
        )
    try:
        res = cleanup_and_optimize_db(THUMBS_DIR, FACES_DIR, FACE_PREVIEWS_DIR)
        return {"ok": True, "result": res, "server": _get_server_info()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal mengoptimasi database: {e}")


@app.get("/api/system/backup")
def api_system_backup(background_tasks: BackgroundTasks):
    if scan_manager.get_status()["running"]:
        raise HTTPException(
            status_code=409,
            detail="Hentikan pemindaian terlebih dahulu sebelum membuat backup.",
        )
    tmp_dir = Path(tempfile.mkdtemp(prefix="findface_backup_"))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"FindFace_Backup_{stamp}.zip"
    zip_path = tmp_dir / zip_filename
    db_snap = tmp_dir / "findface.db"

    def _cleanup_tmp() -> None:
        try:
            for p in tmp_dir.glob("*"):
                p.unlink(missing_ok=True)
            tmp_dir.rmdir()
        except OSError:
            pass

    try:
        backup_sqlite_to_path(db_snap)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_snap, arcname="data/findface.db")
            if REFS_DIR.exists():
                for f in REFS_DIR.iterdir():
                    if f.is_file():
                        zf.write(f, arcname=f"data/references/{f.name}")
            if FACES_DIR.exists():
                for f in FACES_DIR.iterdir():
                    if f.is_file():
                        zf.write(f, arcname=f"data/faces/{f.name}")
        db_snap.unlink(missing_ok=True)
    except Exception as e:
        _cleanup_tmp()
        raise HTTPException(status_code=500, detail=f"Gagal membuat file backup: {e}")

    background_tasks.add_task(_cleanup_tmp)
    return FileResponse(
        str(zip_path),
        media_type="application/zip",
        filename=zip_filename,
    )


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


@app.get("/api/settings/models")
def api_get_model_settings() -> Dict[str, Any]:
    st = face_engine.status
    return {
        "active_profile_id": st["profile_id"],
        "indexed_profile_id": st["indexed_profile_id"],
        "needs_rescan": st["needs_rescan"],
        "status": st,
        "profiles": face_engine.list_profiles(),
        "auto_scan_on_startup": get_setting("auto_scan_on_startup", "1") != "0",
    }


@app.post("/api/settings/model")
def api_switch_model(payload: ModelSwitchPayload) -> Dict[str, Any]:
    if scan_manager.get_status()["running"]:
        raise HTTPException(
            status_code=409,
            detail="Hentikan pemindaian terlebih dahulu sebelum mengganti model AI.",
        )

    def _trigger_rescan() -> None:
        try:
            with db_cursor() as (_, cur):
                cnt = cur.execute("SELECT COUNT(*) FROM source_folders").fetchone()[0]
            if cnt > 0 and not scan_manager.get_status()["running"]:
                scan_manager.start_scan(folder_id=None, force_rescan=True)
        except Exception as e:
            print(f"[ModelSwitch] Gagal memulai rescan otomatis: {e}")

    try:
        st = face_engine.switch_profile_async(
            payload.profile_id,
            auto_rescan=payload.auto_rescan,
            on_ready_rescan=_trigger_rescan,
        )
        return {"ok": True, "status": st}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/api/settings/preferences")
def api_update_preferences(payload: PreferencesPayload) -> Dict[str, Any]:
    if payload.auto_scan_on_startup is not None:
        set_setting("auto_scan_on_startup", "1" if payload.auto_scan_on_startup else "0")
    if payload.allow_lan_access is not None:
        set_setting("allow_lan_access", "1" if payload.allow_lan_access else "0")
    return {
        "ok": True,
        "auto_scan_on_startup": get_setting("auto_scan_on_startup", "1") != "0",
        "allow_lan_access": get_setting("allow_lan_access", "0") == "1",
        "server": _get_server_info(),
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


@app.post("/api/system/copy-image")
def api_copy_image_clipboard(payload: CopyImagePayload, request: Request) -> Dict[str, Any]:
    """Localhost Windows native clipboard fallback for copying an image with EXIF orientation preserved."""
    client_host = request.client.host if request.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(
            status_code=403,
            detail="Clipboard sistem hanya tersedia untuk akses dari komputer lokal. Gunakan klik kanan → Copy image pada browser.",
        )
    target = Path(payload.path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File gambar tidak ditemukan di disk.")
    if os.name != "nt":
        raise HTTPException(status_code=400, detail="Fallback clipboard sistem hanya tersedia di Windows.")

    from PIL import Image, ImageOps

    tmp_png = Path(tempfile.gettempdir()) / f"findface_clip_{uuid.uuid4().hex[:10]}.png"
    try:
        with Image.open(target) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.save(str(tmp_png), format="PNG")

        ps_path = str(tmp_png).replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "Add-Type -AssemblyName System.Drawing; "
            f"$img = [System.Drawing.Image]::FromFile('{ps_path}'); "
            "[System.Windows.Forms.Clipboard]::SetImage($img); "
            "$img.Dispose();"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout or "PowerShell clipboard error").strip())
        return {"ok": True, "filename": target.name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal menyalin gambar ke clipboard: {e}")
    finally:
        _safe_unlink(tmp_png)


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
    if scan_manager.get_status()["running"] or curation_analyzer.get_status()["running"]:
        raise HTTPException(status_code=409, detail="Hentikan pemindaian atau analisis kurasi terlebih dahulu sebelum menghapus folder.")
    with db_cursor() as (_, cur):
        thumbs = cur.execute(
            "SELECT thumb_path FROM photos WHERE source_folder_id = ? UNION SELECT thumb_path FROM curation_items WHERE source_folder_id = ?",
            (folder_id, folder_id),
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
    match_filter: str = Query("all", description="'all', 'matched', or 'unmatched'"),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=0, le=50000),
    show_all: bool = Query(False),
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

    effective_match_filter = "matched" if matched_only else (match_filter or "all").lower()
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
    elif effective_match_filter == "matched":
        where_clauses.append(
            "EXISTS (SELECT 1 FROM detected_faces dfx WHERE dfx.photo_id = p.id AND dfx.matched_person_id IS NOT NULL)"
        )
    elif effective_match_filter == "unmatched":
        where_clauses.append(
            "NOT EXISTS (SELECT 1 FROM detected_faces dfx WHERE dfx.photo_id = p.id AND dfx.matched_person_id IS NOT NULL)"
        )

    where_sql = " AND ".join(where_clauses)
    is_all = show_all or page_size == 0
    effective_page = 1 if is_all else page
    offset = 0 if is_all else (effective_page - 1) * page_size

    with db_cursor() as (_, cur):
        total = cur.execute(
            f"SELECT COUNT(*) FROM photos p WHERE {where_sql}",
            params,
        ).fetchone()[0]

        base_select = f"""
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
        """
        if is_all:
            rows = cur.execute(base_select, params).fetchall()
        else:
            rows = cur.execute(
                base_select + " LIMIT ? OFFSET ?",
                params + [page_size, offset],
            ).fetchall()

        photo_ids = [int(r["id"]) for r in rows]
        faces_by_photo: Dict[int, List[Dict[str, Any]]] = {}
        if photo_ids:
            chunk_size = 500
            for start in range(0, len(photo_ids), chunk_size):
                chunk = photo_ids[start : start + chunk_size]
                ph_placeholders = ",".join("?" for _ in chunk)
                face_rows = cur.execute(
                    f"""
                    SELECT
                        df.id,
                        df.photo_id,
                        df.matched_person_id,
                        df.manual_person_id,
                        df.similarity,
                        pe.name AS person_name,
                        pe.avatar_path
                    FROM detected_faces df
                    LEFT JOIN people pe ON pe.id = df.matched_person_id
                    WHERE df.photo_id IN ({ph_placeholders}) AND df.matched_person_id IS NOT NULL
                    ORDER BY df.manual_person_id IS NULL ASC, df.similarity DESC
                    """,
                    chunk,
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
                                "is_manual": fr["manual_person_id"] is not None,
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

    total_pages = 1 if is_all else max(1, (total + page_size - 1) // page_size)
    return {
        "total": total,
        "page": effective_page,
        "page_size": 0 if is_all else page_size,
        "show_all": is_all,
        "total_pages": total_pages,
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
                pe.avatar_path,
                (SELECT COUNT(*) FROM person_references r WHERE r.person_id = df.matched_person_id) AS person_ref_count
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


@app.get("/api/faces/{face_id}/crop")
def api_face_crop(face_id: int):
    with db_cursor() as (_, cur):
        row = cur.execute(
            """
            SELECT df.id, df.photo_id, p.file_path, p.thumb_path
            FROM detected_faces df
            JOIN photos p ON p.id = df.photo_id
            WHERE df.id = ?
            """,
            (face_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")

    photo_id = int(row["photo_id"])
    preview_path = FACE_PREVIEWS_DIR / f"f{face_id}_p{photo_id}.jpg"
    if preview_path.exists():
        return FileResponse(str(preview_path), media_type="image/jpeg")

    with _preview_crop_lock:
        if preview_path.exists():
            return FileResponse(str(preview_path), media_type="image/jpeg")

        # Load the photo once and generate missing crops for all detected faces in this photo
        bgr, img_w, img_h = _load_photo_bgr_for_face(row["file_path"], row["thumb_path"])
        with db_cursor() as (_, cur):
            sibling_faces = cur.execute(
                "SELECT id, bbox_x, bbox_y, bbox_w, bbox_h FROM detected_faces WHERE photo_id = ?",
                (photo_id,),
            ).fetchall()

        for sf in sibling_faces:
            sf_path = FACE_PREVIEWS_DIR / f"f{int(sf['id'])}_p{photo_id}.jpg"
            if sf_path.exists():
                continue
            bbox_px = (
                float(sf["bbox_x"]) * img_w,
                float(sf["bbox_y"]) * img_h,
                float(sf["bbox_w"]) * img_w,
                float(sf["bbox_h"]) * img_h,
            )
            save_face_crop(bgr, bbox_px, sf_path)

    if not preview_path.exists():
        raise HTTPException(status_code=404, detail="Gagal membuat pratinjau wajah.")
    return FileResponse(str(preview_path), media_type="image/jpeg")


@app.post("/api/faces/{face_id}/register")
def api_register_detected_face(face_id: int, payload: FaceRegisterPayload) -> Dict[str, Any]:
    clean_name = (payload.name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Nama orang wajib diisi.")

    with db_cursor() as (_, cur):
        face_row = cur.execute(
            """
            SELECT id, photo_id, bbox_x, bbox_y, bbox_w, bbox_h, det_score, embedding, embedding_dim
            FROM detected_faces
            WHERE id = ?
            """,
            (face_id,),
        ).fetchone()
        if not face_row:
            raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")

        photo_id = int(face_row["photo_id"])
        photo_row = cur.execute(
            "SELECT id, file_path, filename, thumb_path FROM photos WHERE id = ?",
            (photo_id,),
        ).fetchone()
        if not photo_row:
            raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

    # Verify source image is readable before creating DB records
    with db_cursor() as (_, cur):
        cur.execute("INSERT INTO people (name, role) VALUES (?, '')", (clean_name,))
        person_id = int(cur.lastrowid)

    try:
        _store_detected_face_as_reference(person_id, face_row, photo_row)
    except Exception:
        with db_cursor() as (_, cur):
            cur.execute("DELETE FROM people WHERE id = ?", (person_id,))
        raise

    with db_cursor() as (_, cur):
        cur.execute(
            "DELETE FROM rejected_matches WHERE face_id = ? AND person_id = ?",
            (face_id, person_id),
        )
        cur.execute(
            "UPDATE detected_faces SET manual_person_id = ?, matched_person_id = ?, similarity = 1.0 WHERE id = ?",
            (person_id, person_id, face_id),
        )

    rematch = recompute_all_matches()
    detail = api_photo_detail(photo_id)
    return {
        "person": get_person_by_id(person_id),
        "photo": detail["photo"],
        "rematch": rematch,
    }


@app.post("/api/faces/{face_id}/add-reference")
def api_add_detected_face_as_reference(
    face_id: int,
    payload: Optional[FaceAddReferencePayload] = None,
) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        face_row = cur.execute(
            """
            SELECT id, photo_id, bbox_x, bbox_y, bbox_w, bbox_h, det_score,
                   embedding, embedding_dim, matched_person_id
            FROM detected_faces
            WHERE id = ?
            """,
            (face_id,),
        ).fetchone()
        if not face_row:
            raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")

        target_pid = (
            payload.person_id
            if (payload and payload.person_id is not None)
            else face_row["matched_person_id"]
        )
        if target_pid is None:
            raise HTTPException(status_code=400, detail="Pilih orang tujuan terlebih dahulu.")
        target_pid = int(target_pid)

        person_exists = cur.execute(
            "SELECT 1 FROM people WHERE id = ?", (target_pid,)
        ).fetchone()
        if not person_exists:
            raise HTTPException(status_code=404, detail="Orang tidak ditemukan.")

        ref_cnt = cur.execute(
            "SELECT COUNT(*) FROM person_references WHERE person_id = ?", (target_pid,)
        ).fetchone()[0]
        if ref_cnt >= MAX_REF_PHOTOS_PER_PERSON:
            raise HTTPException(
                status_code=400,
                detail=f"Orang ini sudah memiliki maksimal {MAX_REF_PHOTOS_PER_PERSON} foto bahan.",
            )

        photo_id = int(face_row["photo_id"])
        photo_row = cur.execute(
            "SELECT id, file_path, filename, thumb_path FROM photos WHERE id = ?",
            (photo_id,),
        ).fetchone()
        if not photo_row:
            raise HTTPException(status_code=404, detail="Foto tidak ditemukan.")

    _store_detected_face_as_reference(target_pid, face_row, photo_row)

    with db_cursor() as (_, cur):
        cur.execute(
            "DELETE FROM rejected_matches WHERE face_id = ? AND person_id = ?",
            (face_id, target_pid),
        )
        cur.execute(
            "UPDATE detected_faces SET manual_person_id = ?, matched_person_id = ?, similarity = 1.0 WHERE id = ?",
            (target_pid, target_pid, face_id),
        )

    rematch = recompute_all_matches()
    detail = api_photo_detail(photo_id)
    return {
        "person": get_person_by_id(target_pid),
        "photo": detail["photo"],
        "rematch": rematch,
    }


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
    reference_added = False
    face_row = None
    photo_row = None

    with db_cursor() as (_, cur):
        face_row = cur.execute(
            """
            SELECT id, photo_id, bbox_x, bbox_y, bbox_w, bbox_h, det_score, embedding, embedding_dim
            FROM detected_faces
            WHERE id = ?
            """,
            (face_id,),
        ).fetchone()
        if not face_row:
            raise HTTPException(status_code=404, detail="Wajah tidak ditemukan.")
        photo_id = int(face_row["photo_id"])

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

            if payload.add_as_reference:
                ref_cnt = cur.execute(
                    "SELECT COUNT(*) FROM person_references WHERE person_id = ?",
                    (payload.person_id,),
                ).fetchone()[0]
                if ref_cnt < MAX_REF_PHOTOS_PER_PERSON:
                    photo_row = cur.execute(
                        "SELECT id, file_path, filename, thumb_path FROM photos WHERE id = ?",
                        (photo_id,),
                    ).fetchone()

            # Clear any previous rejection for this (face, person) pair
            cur.execute(
                "DELETE FROM rejected_matches WHERE face_id = ? AND person_id = ?",
                (face_id, payload.person_id),
            )
            cur.execute(
                "UPDATE detected_faces SET manual_person_id = ?, matched_person_id = ?, similarity = 1.0 WHERE id = ?",
                (payload.person_id, payload.person_id, face_id),
            )

    if payload.person_id is not None and payload.add_as_reference and photo_row is not None:
        _store_detected_face_as_reference(payload.person_id, face_row, photo_row)
        reference_added = True

    rematch = recompute_all_matches()
    detail = api_photo_detail(photo_id)
    return {
        "photo": detail["photo"],
        "reference_added": reference_added,
        "rematch": rematch,
    }


# --- Folder Sorting / Export Endpoints ---

@app.post("/api/sort/preview")
def api_sort_preview(payload: SortPreviewPayload) -> Dict[str, Any]:
    return preview_sort(
        person_ids=payload.person_ids,
        source_folder_id=payload.source_folder_id,
        use_relative_subpath=payload.use_relative_subpath,
    )


@app.post("/api/sort/start")
def api_sort_start(payload: SortExecutePayload) -> Dict[str, Any]:
    try:
        status = sort_manager.start_sort(
            destination_dir=payload.destination_dir,
            person_ids=payload.person_ids,
            source_folder_id=payload.source_folder_id,
            mode=payload.mode,
            use_relative_subpath=payload.use_relative_subpath,
        )
        return {"sort": status}
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal memulai sorting: {e}")


@app.get("/api/sort/status")
def api_sort_status() -> Dict[str, Any]:
    return {"sort": sort_manager.get_status()}


@app.post("/api/sort/cancel")
def api_sort_cancel() -> Dict[str, Any]:
    cancelled = sort_manager.cancel()
    return {"cancelled": cancelled, "sort": sort_manager.get_status()}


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


# --- Media Quality Curation (Photo & Video) Endpoints ---

def _curation_eff_status_expr(alias: str = "c") -> str:
    return (
        f"CASE "
        f"WHEN {alias}.manual_status = 'keep' THEN 'good' "
        f"WHEN {alias}.manual_status = 'reject' THEN 'unusable' "
        f"ELSE {alias}.auto_status END"
    )


def _format_curation_row(r: Any) -> Dict[str, Any]:
    d = dict(r)
    try:
        issues = json.loads(d.get("issues_json") or "[]")
    except Exception:
        issues = []
    d["issues"] = issues
    d["issue_labels"] = [ISSUE_LABELS.get(k, k) for k in issues]
    manual = d.get("manual_status")
    if manual == "keep":
        d["effective_status"] = "good"
    elif manual == "reject":
        d["effective_status"] = "unusable"
    else:
        d["effective_status"] = d.get("auto_status") or "good"
    d.pop("color_hist", None)
    return d


@app.get("/api/curation/status")
def api_curation_status() -> Dict[str, Any]:
    return {
        "analyze": curation_analyzer.get_status(),
        "sort": curation_sort_manager.get_status(),
        "stats": get_curation_stats(),
        "settings": get_quality_settings(),
    }


@app.post("/api/curation/analyze/start")
def api_curation_analyze_start(payload: CurationAnalyzePayload) -> Dict[str, Any]:
    try:
        st = curation_analyzer.start_analyze(
            folder_id=payload.folder_id,
            force_rescan=payload.force_rescan,
        )
        return {"analyze": st}
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/curation/analyze/cancel")
def api_curation_analyze_cancel() -> Dict[str, Any]:
    cancelled = curation_analyzer.cancel()
    return {"cancelled": cancelled, "analyze": curation_analyzer.get_status()}


@app.get("/api/curation/settings")
def api_curation_get_settings() -> Dict[str, Any]:
    return get_quality_settings()


@app.post("/api/curation/settings")
def api_curation_update_settings(payload: CurationSettingsPayload) -> Dict[str, Any]:
    settings = save_quality_settings(
        preset_id=payload.preset,
        custom_thresholds=payload.thresholds,
    )
    recalc = recompute_all_classifications(settings)
    return {
        "settings": settings,
        "recalc": recalc,
        "stats": recalc["stats"],
    }


def _build_curation_where(
    status: str = "all",
    media_type: str = "all",
    issue: str = "all",
    source_folder_id: Optional[int] = None,
    parent_folder: Optional[str] = None,
    search: Optional[str] = None,
) -> tuple:
    eff_expr = _curation_eff_status_expr("c")
    where_clauses: List[str] = ["1=1"]
    params: List[Any] = []

    st = (status or "all").lower()
    if st == "unusable":
        where_clauses.append(f"({eff_expr}) = 'unusable'")
    elif st == "review":
        where_clauses.append(f"({eff_expr}) = 'review'")
    elif st == "flagged":
        where_clauses.append(f"({eff_expr}) IN ('unusable', 'review')")
    elif st == "good":
        where_clauses.append(f"({eff_expr}) = 'good'")
    elif st == "manual":
        where_clauses.append("c.manual_status IS NOT NULL")

    mt = (media_type or "all").lower()
    if mt in ("photo", "video"):
        where_clauses.append("c.media_type = ?")
        params.append(mt)

    iss = (issue or "all").lower()
    if iss == "duplicate_all":
        where_clauses.append("c.dup_group_id IS NOT NULL")
    elif iss == "duplicate":
        where_clauses.append("c.dup_group_id IS NOT NULL AND c.is_dup_best = 0")
    elif iss != "all":
        where_clauses.append("c.issues_json LIKE ?")
        params.append(f'%"{iss}"%')

    if source_folder_id is not None:
        where_clauses.append("c.source_folder_id = ?")
        params.append(source_folder_id)

    if parent_folder:
        where_clauses.append("c.parent_folder_name = ?")
        params.append(parent_folder)

    if search and search.strip():
        q = f"%{search.strip()}%"
        where_clauses.append("(c.filename LIKE ? OR c.parent_folder_name LIKE ? OR c.relative_folder LIKE ?)")
        params.extend([q, q, q])

    return where_clauses, params


@app.get("/api/curation/items")
def api_curation_list_items(
    status: str = Query("flagged"),
    media_type: str = Query("all"),
    issue: str = Query("all"),
    source_folder_id: Optional[int] = Query(None),
    parent_folder: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("worst_score"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
) -> Dict[str, Any]:
    where_clauses, params = _build_curation_where(
        status=status,
        media_type=media_type,
        issue=issue,
        source_folder_id=source_folder_id,
        parent_folder=parent_folder,
        search=search,
    )
    where_sql = " AND ".join(where_clauses)

    order_map = {
        "worst_score": "c.quality_score ASC, c.file_size DESC, c.filename COLLATE NOCASE ASC",
        "best_score": "c.quality_score DESC, c.filename COLLATE NOCASE ASC",
        "largest_size": "c.file_size DESC, c.quality_score ASC",
        "most_blurry": "c.blur_score ASC, c.quality_score ASC",
        "darkest": "c.brightness ASC, c.quality_score ASC",
        "duplicates": "CASE WHEN c.dup_group_id IS NULL THEN 1 ELSE 0 END ASC, c.dup_group_id ASC, c.is_dup_best DESC, c.quality_score DESC",
        "name": "c.parent_folder_name COLLATE NOCASE ASC, c.filename COLLATE NOCASE ASC",
    }
    order_sql = order_map.get(sort_by, order_map["worst_score"])
    offset = (page - 1) * page_size

    with db_cursor() as (_, cur):
        agg = cur.execute(
            f"SELECT COUNT(*) AS cnt, COALESCE(SUM(c.file_size), 0) AS total_bytes FROM curation_items c WHERE {where_sql}",
            params,
        ).fetchone()
        total = int(agg["cnt"] or 0)
        total_bytes = int(agg["total_bytes"] or 0)

        rows = cur.execute(
            f"""
            SELECT
                c.id, c.source_folder_id, c.photo_id, c.file_path, c.filename,
                c.parent_folder_name, c.relative_folder, c.media_type,
                c.file_size, c.file_mtime, c.width, c.height, c.duration_sec,
                c.thumb_path, c.quality_score, c.blur_score, c.brightness,
                c.dark_ratio, c.bright_ratio, c.contrast_score, c.edge_density,
                c.is_corrupt, c.issues_json, c.auto_status, c.manual_status,
                c.dup_group_id, c.is_dup_best, c.dup_distance, c.analyzed_at
            FROM curation_items c
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ? OFFSET ?
            """,
            params + [page_size, offset],
        ).fetchall()

        # Available parent folders facet (excluding parent_folder filter itself)
        pf_where = [c for c in where_clauses if c != "c.parent_folder_name = ?"]
        pf_params: List[Any] = []
        p_idx = 0
        for clause in where_clauses:
            q_cnt = clause.count("?")
            if clause != "c.parent_folder_name = ?":
                pf_params.extend(params[p_idx : p_idx + q_cnt])
            p_idx += q_cnt

        folder_facets = cur.execute(
            f"""
            SELECT c.parent_folder_name AS name, COUNT(*) AS count
            FROM curation_items c
            WHERE {' AND '.join(pf_where)}
            GROUP BY c.parent_folder_name
            ORDER BY c.parent_folder_name COLLATE NOCASE ASC
            """,
            pf_params,
        ).fetchall()

    items = [_format_curation_row(r) for r in rows]
    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "total": total,
        "total_bytes": total_bytes,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "items": items,
        "parent_folders": [dict(f) for f in folder_facets],
        "stats": get_curation_stats(),
    }


@app.get("/api/curation/items/select-ids")
def api_curation_select_ids(
    mode: str = Query("unusable", description="'unusable' | 'duplicates_redundant' | 'flagged' | 'review' | 'filtered'"),
    status: str = Query("all"),
    media_type: str = Query("all"),
    issue: str = Query("all"),
    source_folder_id: Optional[int] = Query(None),
    parent_folder: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
) -> Dict[str, Any]:
    if mode == "unusable":
        where_clauses, params = _build_curation_where(
            status="unusable", media_type=media_type, issue="all",
            source_folder_id=source_folder_id, parent_folder=parent_folder, search=search,
        )
    elif mode == "duplicates_redundant":
        where_clauses, params = _build_curation_where(
            status="all", media_type=media_type, issue="duplicate",
            source_folder_id=source_folder_id, parent_folder=parent_folder, search=search,
        )
        # Never auto-select items user explicitly marked 'keep'
        where_clauses.append("(c.manual_status IS NULL OR c.manual_status != 'keep')")
    elif mode == "flagged":
        where_clauses, params = _build_curation_where(
            status="flagged", media_type=media_type, issue="all",
            source_folder_id=source_folder_id, parent_folder=parent_folder, search=search,
        )
    elif mode == "review":
        where_clauses, params = _build_curation_where(
            status="review", media_type=media_type, issue="all",
            source_folder_id=source_folder_id, parent_folder=parent_folder, search=search,
        )
    else:
        where_clauses, params = _build_curation_where(
            status=status, media_type=media_type, issue=issue,
            source_folder_id=source_folder_id, parent_folder=parent_folder, search=search,
        )

    where_sql = " AND ".join(where_clauses)
    with db_cursor() as (_, cur):
        rows = cur.execute(
            f"SELECT c.id, c.filename, c.media_type, c.file_size FROM curation_items c WHERE {where_sql}",
            params,
        ).fetchall()

    ids = [int(r["id"]) for r in rows]
    total_bytes = sum(int(r["file_size"] or 0) for r in rows)
    photo_cnt = sum(1 for r in rows if r["media_type"] != "video")
    video_cnt = sum(1 for r in rows if r["media_type"] == "video")
    samples = [
        {"id": int(r["id"]), "filename": r["filename"], "media_type": r["media_type"], "file_size": int(r["file_size"] or 0)}
        for r in rows[:40]
    ]
    return {
        "ids": ids,
        "count": len(ids),
        "photo_count": photo_cnt,
        "video_count": video_cnt,
        "total_bytes": total_bytes,
        "samples": samples,
    }


@app.post("/api/curation/items/summary")
def api_curation_items_summary(payload: CurationDeletePayload) -> Dict[str, Any]:
    clean_ids = sorted({int(i) for i in payload.item_ids if int(i) > 0})
    if not clean_ids:
        return {"count": 0, "photo_count": 0, "video_count": 0, "total_bytes": 0, "samples": []}
    with db_cursor() as (_, cur):
        rows = []
        for start in range(0, len(clean_ids), 500):
            chunk = clean_ids[start : start + 500]
            ph = ",".join("?" for _ in chunk)
            rows.extend(
                cur.execute(
                    f"SELECT id, filename, parent_folder_name, media_type, file_size FROM curation_items WHERE id IN ({ph})",
                    chunk,
                ).fetchall()
            )
    total_bytes = sum(int(r["file_size"] or 0) for r in rows)
    photo_cnt = sum(1 for r in rows if r["media_type"] != "video")
    video_cnt = sum(1 for r in rows if r["media_type"] == "video")
    samples = [
        {
            "id": int(r["id"]),
            "filename": r["filename"],
            "parent_folder_name": r["parent_folder_name"],
            "media_type": r["media_type"],
            "file_size": int(r["file_size"] or 0),
        }
        for r in rows[:50]
    ]
    return {
        "count": len(rows),
        "photo_count": photo_cnt,
        "video_count": video_cnt,
        "total_bytes": total_bytes,
        "samples": samples,
    }


@app.get("/api/curation/items/{item_id}")
def api_curation_item_detail(item_id: int) -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        row = cur.execute(
            """
            SELECT c.*, sf.name AS source_folder_name
            FROM curation_items c
            LEFT JOIN source_folders sf ON sf.id = c.source_folder_id
            WHERE c.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item media tidak ditemukan.")

        item = _format_curation_row(row)
        item["file_exists"] = Path(item["file_path"]).exists()

        dup_siblings: List[Dict[str, Any]] = []
        if item.get("dup_group_id"):
            sib_rows = cur.execute(
                """
                SELECT id, filename, media_type, file_size, width, height, thumb_path,
                       quality_score, blur_score, auto_status, manual_status, is_dup_best, dup_distance, issues_json
                FROM curation_items
                WHERE dup_group_id = ?
                ORDER BY is_dup_best DESC, quality_score DESC
                """,
                (item["dup_group_id"],),
            ).fetchall()
            dup_siblings = [_format_curation_row(s) for s in sib_rows]
        item["dup_siblings"] = dup_siblings
    return {"item": item}


@app.get("/api/curation/items/{item_id}/media")
def api_curation_item_media(item_id: int):
    with db_cursor() as (_, cur):
        row = cur.execute(
            "SELECT file_path, thumb_path, media_type FROM curation_items WHERE id = ?",
            (item_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Media tidak ditemukan.")
    orig = Path(row["file_path"])
    if orig.exists():
        mime, _ = mimetypes.guess_type(str(orig))
        return FileResponse(str(orig), media_type=mime or None)
    if row["media_type"] != "video" and row["thumb_path"] and (THUMBS_DIR / row["thumb_path"]).exists():
        return FileResponse(str(THUMBS_DIR / row["thumb_path"]), media_type="image/jpeg")
    raise HTTPException(status_code=404, detail="File media asli tidak ditemukan di disk.")


@app.post("/api/curation/items/mark")
def api_curation_mark_items(payload: CurationMarkPayload) -> Dict[str, Any]:
    clean_ids = sorted({int(i) for i in payload.item_ids if int(i) > 0})
    if not clean_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal 1 file untuk diperbarui statusnya.")
    ms = payload.manual_status
    if ms is not None:
        ms = ms.lower().strip()
        if ms not in ("keep", "reject"):
            raise HTTPException(status_code=400, detail="manual_status harus 'keep', 'reject', atau null.")

    with db_cursor() as (_, cur):
        for start in range(0, len(clean_ids), 500):
            chunk = clean_ids[start : start + 500]
            ph = ",".join("?" for _ in chunk)
            cur.execute(
                f"UPDATE curation_items SET manual_status = ? WHERE id IN ({ph})",
                [ms] + chunk,
            )

    return {
        "updated": len(clean_ids),
        "manual_status": ms,
        "stats": get_curation_stats(),
    }


@app.post("/api/curation/delete")
def api_curation_delete(payload: CurationDeletePayload) -> Dict[str, Any]:
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Konfirmasi pengguna wajib diberikan sebelum memindahkan file ke Recycle Bin.")
    try:
        res = delete_curation_items_to_recycle_bin(payload.item_ids)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal memindahkan file ke Recycle Bin: {e}")


@app.post("/api/curation/sort/preview")
def api_curation_sort_preview(payload: CurationSortPreviewPayload) -> Dict[str, Any]:
    return preview_curation_sort(
        scope=payload.scope,
        structure=payload.structure,
        item_ids=payload.item_ids,
        source_folder_id=payload.source_folder_id,
        media_type=payload.media_type,
        preserve_subfolders=payload.preserve_subfolders,
    )


@app.post("/api/curation/sort/start")
def api_curation_sort_start(payload: CurationSortExecutePayload) -> Dict[str, Any]:
    try:
        st = curation_sort_manager.start_sort(
            destination_dir=payload.destination_dir,
            scope=payload.scope,
            structure=payload.structure,
            mode=payload.mode,
            item_ids=payload.item_ids,
            source_folder_id=payload.source_folder_id,
            media_type=payload.media_type,
            preserve_subfolders=payload.preserve_subfolders,
        )
        return {"sort": st}
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal memulai sortir kurasi: {e}")


@app.post("/api/curation/sort/cancel")
def api_curation_sort_cancel() -> Dict[str, Any]:
    cancelled = curation_sort_manager.cancel()
    return {"cancelled": cancelled, "sort": curation_sort_manager.get_status()}


@app.get("/api/curation/history")
def api_curation_history() -> Dict[str, Any]:
    with db_cursor() as (_, cur):
        rows = cur.execute(
            "SELECT * FROM curation_history ORDER BY id DESC LIMIT 25"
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
