# -*- coding: utf-8 -*-
"""DriveRadar v3 auto-radar and deduplication engine.

Single-pass indexing builds a drive's ASCII tree map and stores file metadata
(size + 3-point quick hash) in SQLite keyed by hardware ``volume_serial``.

Auto-Radar analysis detects, without any manual Master/Cleanup role split:
1. Exact duplicate clusters verified via Size -> Quick Hash -> full SHA-256.
2. Unique assets inside Collect/Cleanup folders (protected from quarantine).
3. Suspected trimmed clips and camera filename collisions (read-only warnings).
4. Single-copy high-risk folders with zero backup on any other drive.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from . import drive_identity, mapper
from .mapper import (
    MEDIA_EXTS,
    QUARANTINE_PREFIX,
    format_size,
    strip_long_prefix,
    win_long_path,
)

DEFAULT_PROTECTED_EXTS: Set[str] = {
    ".prproj", ".aep", ".drp", ".fcpxml", ".fcpbundle", ".xml", ".aaf", ".omf",
    ".edl", ".psd", ".psb", ".ai", ".eps", ".indd", ".srt", ".ass", ".ssa",
    ".vtt", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".pdf", ".txt",
    ".rtf", ".cube", ".3dl", ".look", ".mogrt", ".prfpset", ".ffx", ".sesx",
    ".als", ".cpr", ".ptx",
}

CLEANUP_KEYWORDS = [
    "copied_", "collect", "transcoded_", "old", "backup", "back up", "bkp",
    "temp", "cache", "proxy", "proxies", "preview", "auto-save", "autosave",
    "تدوین اول", "کالکت", "بکاپ", "قدیمی", "قابل حذف", "حذف نمیشه", "موقت",
    "تکراری", "اضافی", "for colourist", "for colorist", "for sound",
]

MASTER_KEYWORDS = [
    "rush", "rushes", "راش", "final export", "final", "master", "مستر",
    "تدوین دوم", "new edit", "اصلی", "خروجی نهایی", "01- rush", "02- rush",
    "2 rush",
]

COLLECT_MARKERS = [
    "collect", "copied_", "transcoded_", "cleanup", "کالکت", "کپی",
    "for colourist", "for colorist", "for sound",
]

CAMERA_NAME_PATTERNS = [
    re.compile(r"^c\d{4,}$", re.IGNORECASE),
    re.compile(r"^mvi_\d{4,}$", re.IGNORECASE),
    re.compile(r"^img_\d{4,}$", re.IGNORECASE),
    re.compile(r"^dsc\d{4,}$", re.IGNORECASE),
    re.compile(r"^zoom\d{4,}$", re.IGNORECASE),
    re.compile(r"^gopr\d{4,}$", re.IGNORECASE),
    re.compile(r"^gx\d{6,}$", re.IGNORECASE),
    re.compile(r"^gh\d{6,}$", re.IGNORECASE),
    re.compile(r"^dji_\d{4,}", re.IGNORECASE),
    re.compile(r"^\d{5}$"),
    re.compile(r"^clip\d+", re.IGNORECASE),
    re.compile(r"^m2u\d{5}$", re.IGNORECASE),
]

DEFAULT_LARGE_FOLDER_BYTES = 50 * 1024 ** 3  # 50 GB


# ---------------------------------------------------------------------------
# Hashing / probing utilities
# ---------------------------------------------------------------------------

def compute_quick_hash(filepath: str, chunk_size: int = 65536) -> str:
    """3-point quick hash: file size + 64KB from head, middle and tail."""
    lp = win_long_path(filepath)
    size = os.path.getsize(lp)
    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    with open(lp, "rb") as f:
        if size <= chunk_size * 3:
            h.update(f.read())
        else:
            h.update(f.read(chunk_size))
            f.seek(size // 2 - chunk_size // 2)
            h.update(f.read(chunk_size))
            f.seek(max(0, size - chunk_size))
            h.update(f.read(chunk_size))
    return h.hexdigest()


def compute_full_sha256(
    filepath: str,
    cancel_event: Optional[threading.Event] = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> Optional[str]:
    lp = win_long_path(filepath)
    h = hashlib.sha256()
    with open(lp, "rb") as f:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                return None
            data = f.read(chunk_size)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


def find_ffprobe() -> Optional[str]:
    cmd = shutil.which("ffprobe")
    if cmd:
        return cmd
    local_probe = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ffprobe.exe")
    if os.path.exists(local_probe):
        return local_probe
    return None


def probe_media_duration(filepath: str) -> Optional[float]:
    ffprobe_cmd = find_ffprobe()
    if not ffprobe_cmd:
        return None
    try:
        startupinfo = None
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        result = subprocess.run(
            [
                ffprobe_cmd, "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", strip_long_prefix(win_long_path(filepath)),
            ],
            capture_output=True,
            text=True,
            timeout=8,
            startupinfo=startupinfo,
        )
        val = result.stdout.strip()
        return float(val) if val else None
    except Exception:
        return None


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "—"
    total = int(round(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def is_camera_generic_name(filename: str) -> bool:
    stem = os.path.splitext(filename)[0]
    return any(pat.match(stem) for pat in CAMERA_NAME_PATTERNS)


def norm_path_key(path: str) -> str:
    try:
        return os.path.normcase(os.path.abspath(path))
    except Exception:
        return (path or "").replace("\\", "/").lower()


def _lower_rel(rel_path: str) -> str:
    return (rel_path or "").replace("\\", "/").lower()


def _path_has_keyword(lower_rel: str, keyword: str) -> bool:
    kw = keyword.lower()
    if not kw:
        return False
    if kw.startswith("copied_") or any(ord(ch) > 127 for ch in kw) or "_" in kw or "-" in kw or " " in kw:
        return kw in lower_rel
    return re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", lower_rel) is not None


def is_collect_path(rel_path: str) -> bool:
    lower = _lower_rel(rel_path)
    return any(_path_has_keyword(lower, marker) for marker in COLLECT_MARKERS)


def keep_priority_score(rel_path: str) -> int:
    lower = _lower_rel(rel_path)
    score = 0
    for kw in MASTER_KEYWORDS:
        if _path_has_keyword(lower, kw):
            score += 30
    for kw in CLEANUP_KEYWORDS:
        if _path_has_keyword(lower, kw):
            score -= 30
    return score


def rank_files_for_master(files: Iterable["IndexedFile"]) -> List["IndexedFile"]:
    def key(f: "IndexedFile"):
        parts = [p for p in f.rel_path.replace("\\", "/").split("/") if p]
        return (
            -keep_priority_score(f.rel_path),
            len(parts),
            f.mtime,
            f.rel_path.lower(),
            f.volume_serial,
        )

    return sorted(files, key=key)


# ---------------------------------------------------------------------------
# Catalog DB
# ---------------------------------------------------------------------------

@dataclass
class IndexedFile:
    volume_serial: str
    rel_path: str
    full_path: str
    name: str
    ext: str
    size: int
    mtime: float = 0.0
    quick_hash: str = ""
    full_sha256: str = ""
    is_protected: bool = False
    drive_label: str = ""
    file_id: Optional[int] = None

    @property
    def is_collect(self) -> bool:
        return is_collect_path(self.rel_path)

    def to_dict(self) -> Dict:
        return {
            "file_id": self.file_id,
            "volume_serial": self.volume_serial,
            "rel_path": self.rel_path,
            "full_path": self.full_path,
            "name": self.name,
            "ext": self.ext,
            "size": int(self.size),
            "size_fmt": format_size(self.size),
            "mtime": float(self.mtime),
            "quick_hash": self.quick_hash,
            "full_sha256": self.full_sha256,
            "is_protected": bool(self.is_protected),
            "is_collect": bool(self.is_collect),
            "drive_label": self.drive_label,
        }


class CatalogDB:
    """SQLite catalog keyed by hardware volume serial number."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS drives (
                    volume_serial TEXT PRIMARY KEY,
                    label TEXT DEFAULT '',
                    mount_point TEXT DEFAULT '',
                    root_path TEXT DEFAULT '',
                    total_bytes INTEGER DEFAULT 0,
                    free_bytes INTEGER DEFAULT 0,
                    filesystem TEXT DEFAULT '',
                    drive_type TEXT DEFAULT '',
                    file_count INTEGER DEFAULT 0,
                    total_indexed_bytes INTEGER DEFAULT 0,
                    quick_hashed_count INTEGER DEFAULT 0,
                    full_sha_count INTEGER DEFAULT 0,
                    last_scan_at TEXT DEFAULT '',
                    tree_json TEXT DEFAULT '',
                    tree_map TEXT DEFAULT '',
                    scan_errors TEXT DEFAULT '[]'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    volume_serial TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    full_path TEXT DEFAULT '',
                    name TEXT DEFAULT '',
                    ext TEXT DEFAULT '',
                    size INTEGER DEFAULT 0,
                    mtime REAL DEFAULT 0,
                    quick_hash TEXT DEFAULT '',
                    full_sha256 TEXT DEFAULT '',
                    indexed_at TEXT DEFAULT '',
                    UNIQUE(volume_serial, rel_path)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    volume_serial TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    name TEXT DEFAULT '',
                    size INTEGER DEFAULT 0,
                    file_count INTEGER DEFAULT 0,
                    depth INTEGER DEFAULT 0,
                    edit_date TEXT DEFAULT '',
                    media_date TEXT DEFAULT '',
                    name_date TEXT DEFAULT '',
                    fallback_date TEXT DEFAULT '',
                    folded INTEGER DEFAULT 0,
                    UNIQUE(volume_serial, rel_path)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_size ON files(size)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_quick ON files(size, quick_hash)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_sha ON files(full_sha256)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_vol ON files(volume_serial)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_name ON files(name)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_folders_vol ON folders(volume_serial)")

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        return row["value"]

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )

    # -- drives -----------------------------------------------------------
    def replace_drive_index(
        self,
        drive_record: Dict,
        files: List[IndexedFile],
        folders: List[Dict],
    ) -> None:
        serial = drive_record["volume_serial"]
        now_iso = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM files WHERE volume_serial = ?", (serial,))
            conn.execute("DELETE FROM folders WHERE volume_serial = ?", (serial,))
            conn.execute(
                """
                INSERT INTO drives (
                    volume_serial, label, mount_point, root_path, total_bytes, free_bytes,
                    filesystem, drive_type, file_count, total_indexed_bytes,
                    quick_hashed_count, full_sha_count, last_scan_at, tree_json, tree_map, scan_errors
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(volume_serial) DO UPDATE SET
                    label = excluded.label,
                    mount_point = excluded.mount_point,
                    root_path = excluded.root_path,
                    total_bytes = excluded.total_bytes,
                    free_bytes = excluded.free_bytes,
                    filesystem = excluded.filesystem,
                    drive_type = excluded.drive_type,
                    file_count = excluded.file_count,
                    total_indexed_bytes = excluded.total_indexed_bytes,
                    quick_hashed_count = excluded.quick_hashed_count,
                    full_sha_count = excluded.full_sha_count,
                    last_scan_at = excluded.last_scan_at,
                    tree_json = excluded.tree_json,
                    tree_map = excluded.tree_map,
                    scan_errors = excluded.scan_errors
                """,
                (
                    serial,
                    drive_record.get("label", ""),
                    drive_record.get("mount_point", ""),
                    drive_record.get("root_path", ""),
                    int(drive_record.get("total_bytes", 0)),
                    int(drive_record.get("free_bytes", 0)),
                    drive_record.get("filesystem", ""),
                    drive_record.get("drive_type", ""),
                    int(drive_record.get("file_count", len(files))),
                    int(drive_record.get("total_indexed_bytes", sum(f.size for f in files))),
                    int(drive_record.get("quick_hashed_count", 0)),
                    int(drive_record.get("full_sha_count", 0)),
                    drive_record.get("last_scan_at", now_iso),
                    drive_record.get("tree_json", ""),
                    drive_record.get("tree_map", ""),
                    json.dumps(drive_record.get("scan_errors", []), ensure_ascii=False),
                ),
            )
            if files:
                conn.executemany(
                    """
                    INSERT INTO files (
                        volume_serial, rel_path, full_path, name, ext, size, mtime,
                        quick_hash, full_sha256, indexed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            serial,
                            f.rel_path,
                            f.full_path,
                            f.name,
                            f.ext,
                            int(f.size),
                            float(f.mtime),
                            f.quick_hash or "",
                            f.full_sha256 or "",
                            now_iso,
                        )
                        for f in files
                    ],
                )
            if folders:
                conn.executemany(
                    """
                    INSERT INTO folders (
                        volume_serial, rel_path, name, size, file_count, depth,
                        edit_date, media_date, name_date, fallback_date, folded
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            serial,
                            fo["rel_path"],
                            fo.get("name", ""),
                            int(fo.get("size", 0)),
                            int(fo.get("file_count", 0)),
                            int(fo.get("depth", 0)),
                            fo.get("edit_date") or "",
                            fo.get("media_date") or "",
                            fo.get("name_date") or "",
                            fo.get("fallback_date") or "",
                            1 if fo.get("folded") else 0,
                        )
                        for fo in folders
                    ],
                )

    def list_drives(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM drives ORDER BY last_scan_at DESC, volume_serial"
            ).fetchall()
        result: List[Dict] = []
        for row in rows:
            d = dict(row)
            try:
                d["scan_errors"] = json.loads(d.get("scan_errors") or "[]")
            except Exception:
                d["scan_errors"] = []
            result.append(d)
        return result

    def get_drive(self, volume_serial: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM drives WHERE volume_serial = ?", (volume_serial,)
            ).fetchone()
        if row is None:
            return None
        d = dict(row)
        try:
            d["scan_errors"] = json.loads(d.get("scan_errors") or "[]")
        except Exception:
            d["scan_errors"] = []
        return d

    def delete_drive(self, volume_serial: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM files WHERE volume_serial = ?", (volume_serial,))
            conn.execute("DELETE FROM folders WHERE volume_serial = ?", (volume_serial,))
            conn.execute("DELETE FROM drives WHERE volume_serial = ?", (volume_serial,))

    def get_files(self, volume_serial: Optional[str] = None) -> List[IndexedFile]:
        query = (
            "SELECT f.*, COALESCE(d.label, '') AS drive_label "
            "FROM files f LEFT JOIN drives d ON d.volume_serial = f.volume_serial"
        )
        params: Tuple = ()
        if volume_serial is not None:
            query += " WHERE f.volume_serial = ?"
            params = (volume_serial,)
        query += " ORDER BY f.volume_serial, f.rel_path"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        out: List[IndexedFile] = []
        for row in rows:
            ext = row["ext"] or os.path.splitext(row["name"])[1].lower()
            out.append(
                IndexedFile(
                    file_id=row["id"],
                    volume_serial=row["volume_serial"],
                    rel_path=row["rel_path"],
                    full_path=row["full_path"],
                    name=row["name"],
                    ext=ext,
                    size=int(row["size"]),
                    mtime=float(row["mtime"]),
                    quick_hash=row["quick_hash"] or "",
                    full_sha256=row["full_sha256"] or "",
                    is_protected=ext in DEFAULT_PROTECTED_EXTS,
                    drive_label=row["drive_label"] or "",
                )
            )
        return out

    def update_full_sha256(self, file_id: int, sha256: str) -> None:
        if not file_id or not sha256:
            return
        with self._connect() as conn:
            conn.execute("UPDATE files SET full_sha256 = ? WHERE id = ?", (sha256, file_id))
            conn.execute(
                "UPDATE drives SET full_sha_count = "
                "(SELECT COUNT(*) FROM files WHERE volume_serial = drives.volume_serial AND full_sha256 <> '')"
            )

    def get_folders(self, volume_serial: Optional[str] = None) -> List[Dict]:
        query = "SELECT * FROM folders"
        params: Tuple = ()
        if volume_serial is not None:
            query += " WHERE volume_serial = ?"
            params = (volume_serial,)
        query += " ORDER BY volume_serial, depth, rel_path"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def get_tree_map(self, volume_serial: str, calendar: Optional[str] = None) -> str:
        drive = self.get_drive(volume_serial)
        if not drive:
            return ""
        if calendar and drive.get("tree_json"):
            try:
                root = mapper.tree_from_json(json.loads(drive["tree_json"]))
                return mapper.render_tree(root, calendar=calendar)
            except Exception:
                pass
        return drive.get("tree_map", "") or ""


# ---------------------------------------------------------------------------
# Findings models
# ---------------------------------------------------------------------------

@dataclass
class DuplicateCandidate:
    file: IndexedFile
    is_protected: bool = False
    can_quarantine: bool = True
    is_collect: bool = False
    reason: str = ""

    def to_dict(self) -> Dict:
        return {
            "file": self.file.to_dict(),
            "is_protected": bool(self.is_protected),
            "can_quarantine": bool(self.can_quarantine),
            "is_collect": bool(self.is_collect),
            "reason": self.reason,
        }


@dataclass
class DuplicateCluster:
    cluster_id: int
    sha256: str
    size: int
    master: IndexedFile
    duplicates: List[DuplicateCandidate] = field(default_factory=list)
    verified: bool = True
    verification: str = "full_sha256"
    reason: str = ""

    @property
    def reclaimable_bytes(self) -> int:
        return sum(c.file.size for c in self.duplicates if c.can_quarantine)

    @property
    def duplicate_paths(self) -> List[str]:
        return [c.file.full_path for c in self.duplicates]

    @property
    def all_files(self) -> List[IndexedFile]:
        return [self.master] + [c.file for c in self.duplicates]

    def to_dict(self) -> Dict:
        return {
            "cluster_id": self.cluster_id,
            "sha256": self.sha256,
            "sha256_short": self.sha256[:12],
            "size": int(self.size),
            "size_fmt": format_size(self.size),
            "verified": bool(self.verified),
            "verification": self.verification,
            "reason": self.reason,
            "master": self.master.to_dict(),
            "duplicates": [c.to_dict() for c in self.duplicates],
            "duplicate_paths": self.duplicate_paths,
            "reclaimable_bytes": self.reclaimable_bytes,
            "reclaimable_fmt": format_size(self.reclaimable_bytes),
        }


@dataclass
class UniqueCollectAsset:
    file: IndexedFile
    folder: str
    reason: str = "unique_asset_in_collect"
    protected: bool = True

    def to_dict(self) -> Dict:
        return {
            "file": self.file.to_dict(),
            "folder": self.folder,
            "reason": self.reason,
            "protected": True,
        }


@dataclass
class SuspectedCollision:
    filename: str
    master_file: IndexedFile
    other_file: IndexedFile
    size_ratio_pct: float
    same_size: bool
    category: str
    diagnosis: str
    read_only: bool = True
    master_duration: Optional[float] = None
    other_duration: Optional[float] = None

    @property
    def larger_file(self) -> IndexedFile:
        return self.master_file

    @property
    def smaller_file(self) -> IndexedFile:
        return self.other_file

    def to_dict(self) -> Dict:
        return {
            "filename": self.filename,
            "master_file": self.master_file.to_dict(),
            "other_file": self.other_file.to_dict(),
            "larger_path": self.master_file.full_path,
            "larger_size": int(self.master_file.size),
            "larger_size_fmt": format_size(self.master_file.size),
            "smaller_path": self.other_file.full_path,
            "smaller_size": int(self.other_file.size),
            "smaller_size_fmt": format_size(self.other_file.size),
            "size_ratio_pct": round(float(self.size_ratio_pct), 1),
            "same_size": bool(self.same_size),
            "category": self.category,
            "diagnosis": self.diagnosis,
            "read_only": True,
            "protected": True,
            "master_duration": self.master_duration,
            "other_duration": self.other_duration,
            "master_duration_fmt": format_duration(self.master_duration),
            "other_duration_fmt": format_duration(self.other_duration),
        }


@dataclass
class SingleCopyFolder:
    volume_serial: str
    drive_label: str
    rel_path: str
    name: str
    size: int
    file_count: int
    backup_pct: float = 0.0
    backed_up_bytes: int = 0
    risk: str = "zero_backup"

    def to_dict(self) -> Dict:
        return {
            "volume_serial": self.volume_serial,
            "drive_label": self.drive_label,
            "rel_path": self.rel_path,
            "name": self.name,
            "size": int(self.size),
            "size_fmt": format_size(self.size),
            "file_count": int(self.file_count),
            "backup_pct": float(self.backup_pct),
            "backed_up_bytes": int(self.backed_up_bytes),
            "risk": self.risk,
        }


@dataclass
class UnverifiedCluster:
    size: int
    quick_hash: str
    files: List[IndexedFile] = field(default_factory=list)
    reason: str = "full_sha256_verification_required"

    def to_dict(self) -> Dict:
        return {
            "size": int(self.size),
            "size_fmt": format_size(self.size),
            "quick_hash": self.quick_hash,
            "reason": self.reason,
            "files": [f.to_dict() for f in self.files],
        }


@dataclass
class RadarFindings:
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    clusters: List[DuplicateCluster] = field(default_factory=list)
    unique_collect_assets: List[UniqueCollectAsset] = field(default_factory=list)
    suspected_collisions: List[SuspectedCollision] = field(default_factory=list)
    single_copy_folders: List[SingleCopyFolder] = field(default_factory=list)
    unverified_clusters: List[UnverifiedCluster] = field(default_factory=list)
    drives: List[Dict] = field(default_factory=list)
    file_count: int = 0
    total_indexed_bytes: int = 0
    errors: List[str] = field(default_factory=list)

    @property
    def reclaimable_bytes(self) -> int:
        return sum(c.reclaimable_bytes for c in self.clusters)

    @property
    def verified_clusters(self) -> List[DuplicateCluster]:
        return [c for c in self.clusters if c.verified]

    def cluster_by_id(self, cluster_id: int) -> Optional[DuplicateCluster]:
        for c in self.clusters:
            if c.cluster_id == cluster_id:
                return c
        return None

    def all_duplicate_path_keys(self) -> Set[str]:
        keys: Set[str] = set()
        for c in self.clusters:
            for d in c.duplicates:
                keys.add(norm_path_key(d.file.full_path))
                keys.add(norm_path_key(d.file.rel_path))
        return keys

    def unique_collect_path_keys(self) -> Set[str]:
        keys: Set[str] = set()
        for a in self.unique_collect_assets:
            keys.add(norm_path_key(a.file.full_path))
            keys.add(norm_path_key(a.file.rel_path))
        return keys

    def to_dict(self) -> Dict:
        return {
            "generated_at": self.generated_at,
            "stats": {
                "drive_count": len(self.drives),
                "file_count": int(self.file_count),
                "total_indexed_bytes": int(self.total_indexed_bytes),
                "total_indexed_fmt": format_size(self.total_indexed_bytes),
                "duplicate_clusters": len(self.clusters),
                "verified_duplicate_clusters": len(self.verified_clusters),
                "reclaimable_bytes": self.reclaimable_bytes,
                "reclaimable_fmt": format_size(self.reclaimable_bytes),
                "unique_collect_assets": len(self.unique_collect_assets),
                "suspected_collisions": len(self.suspected_collisions),
                "single_copy_folders": len(self.single_copy_folders),
                "unverified_clusters": len(self.unverified_clusters),
            },
            "drives": self.drives,
            "clusters": [c.to_dict() for c in self.clusters],
            "unique_collect_assets": [a.to_dict() for a in self.unique_collect_assets],
            "suspected_collisions": [c.to_dict() for c in self.suspected_collisions],
            "single_copy_folders": [f.to_dict() for f in self.single_copy_folders],
            "unverified_clusters": [u.to_dict() for u in self.unverified_clusters],
            "errors": self.errors[:50],
        }


# ---------------------------------------------------------------------------
# Radar Engine
# ---------------------------------------------------------------------------

class RadarEngine:
    def __init__(self, app_dir: str, db_path: Optional[str] = None):
        self.app_dir = app_dir
        self.db_path = db_path or os.path.join(app_dir, "driveradar_catalog.db")
        self.catalog = CatalogDB(self.db_path)

    # -- indexing ---------------------------------------------------------
    def index_drive(
        self,
        root_path: str,
        calendar: str = "shamsi",
        drive_info: Optional[drive_identity.DriveInfo] = None,
        compute_full: bool = False,
        min_size_bytes: int = 0,
        cancel_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        t0 = time.time()
        abs_root = os.path.abspath(root_path)
        if not os.path.exists(win_long_path(abs_root)):
            raise FileNotFoundError(abs_root)

        info = drive_info or drive_identity.get_volume_info(abs_root)
        serial = info.volume_serial.upper()

        # Carry forward cached full SHA-256 for unchanged files on re-scan.
        old_hashes: Dict[str, Tuple[int, str, str]] = {}
        for old in self.catalog.get_files(serial):
            if old.full_sha256:
                old_hashes[old.rel_path] = (old.size, old.quick_hash, old.full_sha256)

        if progress_cb:
            progress_cb("Mapping folders", 1.0, abs_root)

        scan = mapper.scan_tree(
            abs_root,
            collect_files=True,
            min_size_bytes=min_size_bytes,
            cancel_event=cancel_event,
            progress_cb=progress_cb,
        )
        if scan.cancelled:
            return {
                "cancelled": True,
                "volume_serial": serial,
                "errors": scan.errors,
                "elapsed_sec": time.time() - t0,
            }

        errors = list(scan.errors)
        total_files = len(scan.files)
        files: List[IndexedFile] = []
        quick_count = 0
        full_count = 0
        done = 0

        for sf in scan.files:
            if cancel_event is not None and cancel_event.is_set():
                return {
                    "cancelled": True,
                    "volume_serial": serial,
                    "errors": errors,
                    "elapsed_sec": time.time() - t0,
                }
            done += 1
            if progress_cb and (done == 1 or done % 25 == 0 or done == total_files):
                pct = 10.0 + 80.0 * (done / max(1, total_files))
                progress_cb("Indexing files (3-point quick hash)", pct, sf.name)
            qh = ""
            try:
                qh = compute_quick_hash(sf.path)
                quick_count += 1
            except Exception as exc:
                errors.append(f"Quick hash error for {sf.path}: {exc}")

            fh = ""
            cached = old_hashes.get(sf.rel_path)
            if cached and cached[0] == sf.size and cached[1] == qh and cached[2]:
                fh = cached[2]
            elif compute_full and qh:
                try:
                    got = compute_full_sha256(sf.path, cancel_event=cancel_event)
                    if got is None:
                        return {
                            "cancelled": True,
                            "volume_serial": serial,
                            "errors": errors,
                            "elapsed_sec": time.time() - t0,
                        }
                    fh = got
                except Exception as exc:
                    errors.append(f"SHA-256 error for {sf.path}: {exc}")

            if fh:
                full_count += 1
            files.append(
                IndexedFile(
                    volume_serial=serial,
                    rel_path=sf.rel_path,
                    full_path=sf.path,
                    name=sf.name,
                    ext=sf.ext,
                    size=sf.size,
                    mtime=sf.mtime,
                    quick_hash=qh,
                    full_sha256=fh,
                    is_protected=sf.ext in DEFAULT_PROTECTED_EXTS,
                    drive_label=info.label,
                )
            )

        tree_map = mapper.render_tree(scan.root, calendar=calendar)
        tree_json = json.dumps(scan.tree_to_json(), ensure_ascii=False) if scan.root else ""
        folders = mapper.collect_folder_records(scan.root)
        now_iso = datetime.now().isoformat()
        drive_record = {
            "volume_serial": serial,
            "label": info.label or "",
            "mount_point": info.mount_point or "",
            "root_path": abs_root,
            "total_bytes": int(info.total_bytes),
            "free_bytes": int(info.free_bytes),
            "filesystem": info.filesystem or "",
            "drive_type": info.drive_type or "",
            "file_count": len(files),
            "total_indexed_bytes": sum(f.size for f in files),
            "quick_hashed_count": quick_count,
            "full_sha_count": full_count,
            "last_scan_at": now_iso,
            "tree_json": tree_json,
            "tree_map": tree_map,
            "scan_errors": errors[:100],
        }
        self.catalog.replace_drive_index(drive_record, files, folders)
        if progress_cb:
            progress_cb("Scan complete", 100.0, info.label or serial)

        return {
            "cancelled": False,
            "volume_serial": serial,
            "label": info.label or "",
            "file_count": len(files),
            "total_bytes": drive_record["total_indexed_bytes"],
            "total_size_fmt": format_size(drive_record["total_indexed_bytes"]),
            "quick_hashed_count": quick_count,
            "full_sha_count": full_count,
            "folder_count": len(folders),
            "tree_map": tree_map,
            "errors": errors[:50],
            "elapsed_sec": time.time() - t0,
        }

    # -- auto-radar analysis ---------------------------------------------
    def analyze_fleet(
        self,
        online_drives: Optional[List[drive_identity.DriveInfo]] = None,
        large_folder_threshold: int = DEFAULT_LARGE_FOLDER_BYTES,
        cancel_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> RadarFindings:
        findings = RadarFindings()
        drives = self.catalog.list_drives()
        findings.drives = [
            {
                "volume_serial": d["volume_serial"],
                "label": d.get("label", ""),
                "file_count": d.get("file_count", 0),
                "total_indexed_bytes": d.get("total_indexed_bytes", 0),
                "total_indexed_fmt": format_size(d.get("total_indexed_bytes", 0)),
                "last_scan_at": d.get("last_scan_at", ""),
                "tree_map": self.catalog.get_tree_map(d["volume_serial"]),
            }
            for d in drives
        ]
        drives_by_serial = {d["volume_serial"].upper(): d for d in drives}

        files = self.catalog.get_files()
        findings.file_count = len(files)
        findings.total_indexed_bytes = sum(f.size for f in files)
        if not files:
            return findings

        online = online_drives if online_drives is not None else drive_identity.list_drives()
        online_map = {d.volume_serial.upper(): d for d in online}

        def resolve_path(f: IndexedFile) -> Optional[str]:
            if f.full_path and os.path.exists(win_long_path(f.full_path)):
                return f.full_path
            drive = online_map.get(f.volume_serial.upper())
            if drive is not None:
                stored_drive, tail = os.path.splitdrive(f.full_path or "")
                if tail:
                    cand = os.path.join(drive.mount_point, tail.lstrip("\\/"))
                    if os.path.exists(win_long_path(cand)):
                        return cand
                cand = os.path.join(drive.mount_point, *[p for p in f.rel_path.split("/") if p])
                if os.path.exists(win_long_path(cand)):
                    return cand
            d = drives_by_serial.get(f.volume_serial.upper())
            if d and d.get("root_path"):
                cand = os.path.join(d["root_path"], *[p for p in f.rel_path.split("/") if p])
                if os.path.exists(win_long_path(cand)):
                    return cand
            return None

        # Step 1: quick-hash candidate groups.
        quick_groups: Dict[Tuple[int, str], List[IndexedFile]] = defaultdict(list)
        for f in files:
            if f.quick_hash and f.size > 0:
                quick_groups[(f.size, f.quick_hash)].append(f)

        candidate_groups = [g for g in quick_groups.values() if len(g) > 1]
        unverified: List[UnverifiedCluster] = []
        total_candidates = sum(len(g) for g in candidate_groups)
        done = 0

        # Step 2: full SHA-256 verification for quick-hash candidates.
        for group in candidate_groups:
            group_unverified: List[IndexedFile] = []
            for f in group:
                if cancel_event is not None and cancel_event.is_set():
                    return findings
                done += 1
                if progress_cb and (done == 1 or done % 10 == 0 or done == total_candidates):
                    pct = 20.0 + 60.0 * (done / max(1, total_candidates))
                    progress_cb("Verifying full SHA-256", pct, f.name)
                if f.full_sha256:
                    continue
                path = resolve_path(f)
                if not path:
                    group_unverified.append(f)
                    continue
                try:
                    sha = compute_full_sha256(path, cancel_event=cancel_event)
                    if sha is None:
                        return findings
                    f.full_sha256 = sha
                    self.catalog.update_full_sha256(f.file_id or 0, sha)
                except Exception as exc:
                    findings.errors.append(f"SHA-256 verification failed for {f.full_path}: {exc}")
                    group_unverified.append(f)
            if group_unverified:
                unverified.append(
                    UnverifiedCluster(
                        size=group[0].size,
                        quick_hash=group[0].quick_hash,
                        files=list(group),
                        reason="full_sha256_verification_required",
                    )
                )
        findings.unverified_clusters = unverified

        # Step 3: exact duplicate clusters by verified full SHA-256.
        sha_groups: Dict[str, List[IndexedFile]] = defaultdict(list)
        for f in files:
            if f.full_sha256:
                sha_groups[f.full_sha256].append(f)

        clusters: List[DuplicateCluster] = []
        for sha, group in sha_groups.items():
            if len(group) < 2:
                continue
            ranked = rank_files_for_master(group)
            master = ranked[0]
            candidates: List[DuplicateCandidate] = []
            for dup in ranked[1:]:
                ext_protected = dup.ext in DEFAULT_PROTECTED_EXTS
                is_coll = dup.is_collect
                reason = self._explain_choice(master, dup)
                candidates.append(
                    DuplicateCandidate(
                        file=dup,
                        is_protected=ext_protected,
                        can_quarantine=not ext_protected,
                        is_collect=is_coll,
                        reason=reason,
                    )
                )
            clusters.append(
                DuplicateCluster(
                    cluster_id=0,
                    sha256=sha,
                    size=master.size,
                    master=master,
                    duplicates=candidates,
                    verified=True,
                    verification="full_sha256",
                    reason="Verified byte-identical SHA-256 match",
                )
            )
        clusters.sort(key=lambda c: (-c.size, c.sha256))
        for idx, cluster in enumerate(clusters, start=1):
            cluster.cluster_id = idx
        findings.clusters = clusters

        # Content location index for uniqueness / backup analysis.
        def content_key(f: IndexedFile) -> Tuple:
            if f.full_sha256:
                return ("sha", f.full_sha256)
            if f.quick_hash:
                return ("quick", f.size, f.quick_hash)
            return ("path", norm_path_key(f.full_path))

        key_counts: Dict[Tuple, int] = defaultdict(int)
        key_locations: Dict[Tuple, Set[str]] = defaultdict(set)
        for f in files:
            k = content_key(f)
            key_counts[k] += 1
            key_locations[k].add(f.volume_serial.upper())

        duplicate_keys: Set[str] = set()
        for c in findings.clusters:
            for cand in c.duplicates:
                duplicate_keys.add(norm_path_key(cand.file.full_path))

        # Step 4: suspected trimmed clips & camera filename collisions (read-only).
        collisions = self._detect_collisions(files, content_key)
        findings.suspected_collisions = collisions
        collision_keys: Set[str] = set()
        for coll in collisions:
            collision_keys.add(norm_path_key(coll.master_file.full_path))
            collision_keys.add(norm_path_key(coll.other_file.full_path))

        # Step 5: unique assets inside Collect/Cleanup folders.
        unique_assets: List[UniqueCollectAsset] = []
        for f in files:
            if not f.quick_hash:
                continue
            if not is_collect_path(f.rel_path):
                continue
            if norm_path_key(f.full_path) in collision_keys:
                # Suspected trim/collision clips are handled by the read-only warnings.
                continue
            k = content_key(f)
            if key_counts[k] != 1:
                continue
            folder = f.rel_path.rsplit("/", 1)[0] if "/" in f.rel_path else ""
            unique_assets.append(
                UniqueCollectAsset(
                    file=f,
                    folder=folder,
                    reason="unique_asset_in_collect",
                    protected=True,
                )
            )
        unique_assets.sort(key=lambda a: (-a.file.size, a.file.rel_path.lower()))
        findings.unique_collect_assets = unique_assets

        # Step 6: single-copy high-risk folders with zero backup elsewhere.
        findings.single_copy_folders = self._detect_single_copy_folders(
            drives_by_serial, files, key_locations, content_key, large_folder_threshold
        )

        if progress_cb:
            progress_cb("Radar analysis complete", 100.0, "")
        return findings

    def _explain_choice(self, master: IndexedFile, dup: IndexedFile) -> str:
        m_low = _lower_rel(master.rel_path)
        d_low = _lower_rel(dup.rel_path)
        for kw in CLEANUP_KEYWORDS:
            if _path_has_keyword(d_low, kw) and not _path_has_keyword(m_low, kw):
                return f"cleanup folder marker: {kw}"
        for kw in MASTER_KEYWORDS:
            if _path_has_keyword(m_low, kw) and not _path_has_keyword(d_low, kw):
                return f"master folder marker: {kw}"
        return "byte-identical SHA-256 match; shallower/original path kept as master"

    def _detect_collisions(
        self,
        files: List[IndexedFile],
        content_key: Callable[[IndexedFile], Tuple],
    ) -> List[SuspectedCollision]:
        by_name: Dict[str, List[IndexedFile]] = defaultdict(list)
        for f in files:
            if f.ext in MEDIA_EXTS:
                by_name[f.name.lower()].append(f)

        results: List[SuspectedCollision] = []
        for name_low, group in by_name.items():
            if len(group) < 2:
                continue
            reps_by_key: Dict[Tuple, IndexedFile] = {}
            for f in group:
                k = content_key(f)
                if k not in reps_by_key:
                    reps_by_key[k] = f
            reps = list(reps_by_key.values())
            if len(reps) < 2:
                continue

            # Larger file always wins; ties use archive keep-priority heuristics.
            ranked = sorted(
                reps,
                key=lambda f: (
                    -f.size,
                    -keep_priority_score(f.rel_path),
                    len(f.rel_path.split("/")),
                    f.mtime,
                    f.rel_path.lower(),
                ),
            )
            master = ranked[0]
            for other in ranked[1:]:
                same_size = master.size == other.size
                if master.size > 0:
                    ratio = (other.size / master.size) * 100.0
                else:
                    ratio = 100.0 if same_size else 0.0
                other_collect = is_collect_path(other.rel_path)
                master_collect = is_collect_path(master.rel_path)
                if same_size:
                    category = "camera_collision"
                    diagnosis = (
                        "Camera filename collision: identical name and size with different bytes. "
                        "Read-only warning — keep BOTH files; never overwrite the larger master."
                    )
                elif ratio < 95.0 and other_collect and not master_collect:
                    category = "premiere_trim_suspect"
                    diagnosis = (
                        "Premiere trim suspect: smaller Collect/Cleanup copy vs larger master. "
                        "Read-only warning — always keep the larger/longer master."
                    )
                elif is_camera_generic_name(name_low):
                    category = "camera_collision"
                    diagnosis = (
                        "Camera filename collision: generic camera name reused for different content. "
                        "Read-only warning — keep BOTH files."
                    )
                elif ratio < 95.0:
                    category = "suspected_trim"
                    diagnosis = (
                        "Same filename with different size: suspected trimmed/re-exported clip. "
                        "Read-only warning — keep the larger/longer master."
                    )
                else:
                    category = "same_name_diff_content"
                    diagnosis = (
                        "Same filename with different content. Read-only warning — manual review required."
                    )
                results.append(
                    SuspectedCollision(
                        filename=master.name,
                        master_file=master,
                        other_file=other,
                        size_ratio_pct=round(ratio, 1),
                        same_size=same_size,
                        category=category,
                        diagnosis=diagnosis,
                        read_only=True,
                    )
                )
        results.sort(key=lambda c: (-c.master_file.size, c.filename.lower(), c.other_file.rel_path.lower()))
        return results

    def _detect_single_copy_folders(
        self,
        drives_by_serial: Dict[str, Dict],
        files: List[IndexedFile],
        key_locations: Dict[Tuple, Set[str]],
        content_key: Callable[[IndexedFile], Tuple],
        threshold_bytes: int,
    ) -> List[SingleCopyFolder]:
        folder_rows = self.catalog.get_folders()
        candidates = [fo for fo in folder_rows if int(fo.get("size", 0)) >= threshold_bytes]
        candidates.sort(key=lambda fo: (int(fo.get("depth", 0)), -int(fo.get("size", 0)), fo["rel_path"].lower()))

        selected: List[Dict] = []
        selected_keys: Dict[str, List[str]] = defaultdict(list)
        for fo in candidates:
            serial = fo["volume_serial"].upper()
            rel = fo["rel_path"]
            if any(rel.startswith(parent + "/") for parent in selected_keys[serial]):
                continue
            selected.append(fo)
            selected_keys[serial].append(rel)

        files_by_volume: Dict[str, List[IndexedFile]] = defaultdict(list)
        for f in files:
            files_by_volume[f.volume_serial.upper()].append(f)

        results: List[SingleCopyFolder] = []
        for fo in selected:
            serial = fo["volume_serial"].upper()
            rel = fo["rel_path"]
            prefix = rel + "/"
            folder_files = [f for f in files_by_volume.get(serial, []) if f.rel_path.startswith(prefix)]
            total = sum(f.size for f in folder_files)
            backed_up = 0
            for f in folder_files:
                locs = key_locations.get(content_key(f), set())
                if any(loc != serial for loc in locs):
                    backed_up += f.size
            backup_pct = round((backed_up / total) * 100.0, 1) if total > 0 else 0.0
            if backed_up == 0 and total > 0:
                d = drives_by_serial.get(serial, {})
                results.append(
                    SingleCopyFolder(
                        volume_serial=serial,
                        drive_label=d.get("label", ""),
                        rel_path=rel,
                        name=fo.get("name", os.path.basename(rel)),
                        size=total,
                        file_count=len(folder_files),
                        backup_pct=0.0,
                        backed_up_bytes=0,
                        risk="zero_backup",
                    )
                )
        results.sort(key=lambda r: (-r.size, r.rel_path.lower()))
        return results

    def render_drive_map(self, volume_serial: str, calendar: str = "shamsi") -> str:
        return self.catalog.get_tree_map(volume_serial, calendar=calendar)

    def enrich_collisions_with_ffprobe(self, findings: RadarFindings) -> int:
        if not find_ffprobe():
            return 0
        count = 0
        for coll in findings.suspected_collisions:
            if coll.master_duration is None:
                coll.master_duration = probe_media_duration(coll.master_file.full_path)
            if coll.other_duration is None:
                coll.other_duration = probe_media_duration(coll.other_file.full_path)
            if coll.master_duration is not None or coll.other_duration is not None:
                count += 1
        return count


def export_findings_csv(findings: RadarFindings, csv_path: str) -> str:
    """Export findings to a UTF-8 (BOM) CSV readable by Excel."""
    abs_path = os.path.abspath(csv_path)
    parent = os.path.dirname(abs_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(abs_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["section", "type", "drive", "path", "other_path", "size_bytes", "size_fmt", "sha256", "detail"]
        )
        for c in findings.clusters:
            for d in c.duplicates:
                writer.writerow([
                    "duplicates", "duplicate_candidate", d.file.volume_serial, d.file.full_path,
                    c.master.full_path, d.file.size, format_size(d.file.size), c.sha256, d.reason,
                ])
            writer.writerow([
                "duplicates", "master", c.master.volume_serial, c.master.full_path,
                "", c.master.size, format_size(c.master.size), c.sha256, c.reason,
            ])
        for a in findings.unique_collect_assets:
            writer.writerow([
                "unique_collect", "protected_asset", a.file.volume_serial, a.file.full_path,
                a.folder, a.file.size, format_size(a.file.size), a.file.full_sha256, a.reason,
            ])
        for coll in findings.suspected_collisions:
            writer.writerow([
                "collisions", coll.category, coll.master_file.volume_serial, coll.master_file.full_path,
                coll.other_file.full_path, coll.master_file.size, format_size(coll.master_file.size),
                coll.master_file.full_sha256, coll.diagnosis,
            ])
        for fo in findings.single_copy_folders:
            writer.writerow([
                "single_copy", fo.risk, fo.volume_serial, fo.rel_path,
                "", fo.size, format_size(fo.size), "", f"backup={fo.backup_pct}%",
            ])
    return abs_path
