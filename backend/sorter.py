import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from .database import db_cursor, set_setting

_INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_folder_name(name: str, fallback: str = "Tanpa_Nama") -> str:
    cleaned = _INVALID_WIN_CHARS.sub("_", (name or "").strip())
    cleaned = cleaned.rstrip(". ")
    if not cleaned:
        return fallback
    # Avoid reserved Windows device names
    if cleaned.upper() in {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }:
        cleaned = f"_{cleaned}"
    return cleaned


def _resolve_unique_dest_path(dest_dir: Path, filename: str, src_path: Path) -> Path:
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    # If same size, check if already copied (avoid duplicate copies on re-export)
    try:
        if candidate.stat().st_size == src_path.stat().st_size:
            return candidate
    except OSError:
        pass
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    idx = 1
    while True:
        alt = dest_dir / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


def _build_export_plan(
    person_ids: Optional[List[int]] = None,
    source_folder_id: Optional[int] = None,
    use_relative_subpath: bool = False,
) -> Dict[str, Any]:
    """Query matched photos per person and build exact sorting plan:
    [Destination] / [Nama Orang] / [Nama Folder Sumber Foto] / [file]
    """
    with db_cursor() as (_, cur):
        where_clauses = ["df.matched_person_id IS NOT NULL"]
        params: List[Any] = []

        if person_ids:
            placeholders = ",".join("?" for _ in person_ids)
            where_clauses.append(f"df.matched_person_id IN ({placeholders})")
            params.extend(person_ids)

        if source_folder_id is not None:
            where_clauses.append("p.source_folder_id = ?")
            params.append(source_folder_id)

        where_sql = " AND ".join(where_clauses)
        rows = cur.execute(
            f"""
            SELECT DISTINCT
                pe.id AS person_id,
                pe.name AS person_name,
                p.id AS photo_id,
                p.file_path,
                p.filename,
                p.parent_folder_name,
                p.relative_folder,
                MAX(df.similarity) AS best_similarity
            FROM detected_faces df
            JOIN people pe ON pe.id = df.matched_person_id
            JOIN photos p ON p.id = df.photo_id
            WHERE {where_sql}
            GROUP BY pe.id, p.id
            ORDER BY pe.name COLLATE NOCASE ASC, p.parent_folder_name COLLATE NOCASE ASC, p.filename COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()

    people_map: Dict[int, Dict[str, Any]] = {}
    items: List[Dict[str, Any]] = []
    unique_folders = set()

    for r in rows:
        pid = int(r["person_id"])
        pname = r["person_name"]
        safe_person = sanitize_folder_name(pname, f"Orang_{pid}")

        if use_relative_subpath and r["relative_folder"]:
            parts = [sanitize_folder_name(seg) for seg in Path(r["relative_folder"]).parts if seg not in ("", ".")]
            sub_folder_rel = os.path.join(*parts) if parts else sanitize_folder_name(r["parent_folder_name"], "Sumber")
        else:
            sub_folder_rel = sanitize_folder_name(r["parent_folder_name"], "Sumber")

        folder_key = os.path.join(safe_person, sub_folder_rel)
        unique_folders.add(folder_key)

        item = {
            "person_id": pid,
            "person_name": pname,
            "safe_person": safe_person,
            "sub_folder": sub_folder_rel,
            "photo_id": int(r["photo_id"]),
            "file_path": r["file_path"],
            "filename": r["filename"],
            "similarity": round(float(r["best_similarity"]), 4),
        }
        items.append(item)

        p_entry = people_map.setdefault(
            pid,
            {
                "person_id": pid,
                "person_name": pname,
                "folder_name": safe_person,
                "photo_count": 0,
                "subfolders": {},
            },
        )
        p_entry["photo_count"] += 1
        p_entry["subfolders"][sub_folder_rel] = p_entry["subfolders"].get(sub_folder_rel, 0) + 1

    # Format subfolder breakdowns nicely
    breakdown = []
    for p_entry in people_map.values():
        breakdown.append(
            {
                "person_id": p_entry["person_id"],
                "person_name": p_entry["person_name"],
                "folder_name": p_entry["folder_name"],
                "photo_count": p_entry["photo_count"],
                "subfolders": [
                    {"name": k, "count": v}
                    for k, v in sorted(p_entry["subfolders"].items(), key=lambda kv: kv[0].lower())
                ],
            }
        )

    return {
        "total_items": len(items),
        "total_people": len(breakdown),
        "total_folders": len(unique_folders),
        "breakdown": breakdown,
        "items": items,
    }


def preview_sort(
    person_ids: Optional[List[int]] = None,
    source_folder_id: Optional[int] = None,
    use_relative_subpath: bool = False,
) -> Dict[str, Any]:
    plan = _build_export_plan(person_ids, source_folder_id, use_relative_subpath)
    return {
        "total_files": plan["total_items"],
        "total_people": plan["total_people"],
        "total_folders": plan["total_folders"],
        "breakdown": plan["breakdown"],
    }


def execute_sort(
    destination_dir: str,
    person_ids: Optional[List[int]] = None,
    source_folder_id: Optional[int] = None,
    mode: str = "copy",
    use_relative_subpath: bool = False,
) -> Dict[str, Any]:
    """Execute sorting into:
    [destination_dir] / [Nama Orang] / [Nama Folder Sumber Foto] / [file]
    """
    if not destination_dir or not destination_dir.strip():
        raise ValueError("Folder tujuan sorting belum diisi.")

    dest_root = Path(destination_dir.strip())
    dest_root.mkdir(parents=True, exist_ok=True)
    set_setting("last_export_dir", str(dest_root))

    mode = mode.lower().strip()
    if mode not in ("copy", "move"):
        raise ValueError("Mode sorting harus 'copy' atau 'move'.")

    plan = _build_export_plan(person_ids, source_folder_id, use_relative_subpath)
    items = plan["items"]
    if not items:
        return {
            "destination_dir": str(dest_root),
            "mode": mode,
            "copied_count": 0,
            "skipped_existing": 0,
            "missing_source": 0,
            "errors": [],
            "total_folders": 0,
            "breakdown": [],
        }

    # Safety: if mode == 'move' and a single photo matches multiple selected people,
    # copy to all except the last person, then move for the last person so we don't lose the source!
    photo_occurrence_counts: Dict[int, int] = {}
    for item in items:
        photo_occurrence_counts[item["photo_id"]] = photo_occurrence_counts.get(item["photo_id"], 0) + 1
    photo_seen_so_far: Dict[int, int] = {}

    copied_count = 0
    skipped_existing = 0
    missing_source = 0
    errors: List[str] = []
    created_folders = set()

    for item in items:
        src = Path(item["file_path"])
        pid_photo = item["photo_id"]
        photo_seen_so_far[pid_photo] = photo_seen_so_far.get(pid_photo, 0) + 1
        is_last_occurrence = photo_seen_so_far[pid_photo] == photo_occurrence_counts[pid_photo]

        if not src.exists():
            missing_source += 1
            continue

        target_dir = dest_root / item["safe_person"] / item["sub_folder"]
        target_dir.mkdir(parents=True, exist_ok=True)
        created_folders.add(str(target_dir))

        target_file = _resolve_unique_dest_path(target_dir, item["filename"], src)
        try:
            if target_file.exists():
                skipped_existing += 1
                if mode == "move" and is_last_occurrence and src.resolve() != target_file.resolve():
                    src.unlink(missing_ok=True)
            else:
                if mode == "move" and is_last_occurrence:
                    shutil.move(str(src), str(target_file))
                else:
                    shutil.copy2(str(src), str(target_file))
                copied_count += 1
        except Exception as e:
            errors.append(f"{item['filename']}: {e}")

    # Save export history
    people_summary = ", ".join(
        f"{b['person_name']} ({b['photo_count']})" for b in plan["breakdown"]
    )
    with db_cursor() as (_, cur):
        cur.execute(
            """
            INSERT INTO export_history (destination_dir, mode, people_summary, total_files, total_folders)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(dest_root), mode, people_summary, copied_count + skipped_existing, len(created_folders)),
        )

    return {
        "destination_dir": str(dest_root),
        "mode": mode,
        "copied_count": copied_count,
        "skipped_existing": skipped_existing,
        "missing_source": missing_source,
        "errors": errors[:20],
        "total_folders": len(created_folders),
        "breakdown": plan["breakdown"],
    }
