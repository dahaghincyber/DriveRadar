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
import ctypes
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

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
DEFAULT_VERIFICATION_MODE = "smart_hybrid"
DEFAULT_SMART_SHA_MAX_BYTES = 500 * 1024 * 1024  # 500 MB
VALID_VERIFICATION_MODES = ("smart_hybrid", "quick_hash", "strict_sha256")
ALLOWED_CLUSTER_VERIFICATIONS = ("full_sha256", "quick_hash_large", "quick_hash")
# Verified full SHA-256 hashes are flushed to the per-drive shard every N files
# (and always immediately on pause / cancel / timeout / completion).
SHA_PERSIST_FLUSH_EVERY = 25


class FileStallTimeoutError(Exception):
    """Raised by compute_full_sha256 / compute_quick_hash when a single file read
    stalls past stall_timeout_sec.

    The caller decides what to do with the stalled file (skip it, keep it
    unverified, never quarantine it) without aborting the rest of the scan.
    """

    def __init__(self, filepath: str, stall_timeout_sec: float):
        super().__init__(f"File read stalled for >{stall_timeout_sec}s: {filepath}")
        self.filepath = filepath
        self.stall_timeout_sec = stall_timeout_sec


def _resolve_stall_timeout(drive_type: Optional[str], stall_timeout_sec: Optional[float]) -> float:
    if stall_timeout_sec is not None:
        return float(stall_timeout_sec)
    if str(drive_type or "").lower() == "fixed":
        return 25.0
    return 45.0


# ---------------------------------------------------------------------------
# Hashing / probing utilities
# ---------------------------------------------------------------------------

def compute_quick_hash(
    filepath: str,
    chunk_size: int = 65536,
    stall_timeout_sec: Optional[float] = None,
    drive_type: Optional[str] = None,
) -> str:
    """3-point quick hash: file size + 64KB from head, middle and tail.

    ``stall_timeout_sec`` (default 15s) runs the same per-file stall watchdog as
    :func:`compute_full_sha256` so a blocked read on a bad sector does not hang
    the indexing pass.
    """
    lp = win_long_path(filepath)
    size = os.path.getsize(lp)
    resolved_timeout = (
        float(stall_timeout_sec) if stall_timeout_sec is not None else 15.0
    )

    h = hashlib.sha256()
    h.update(str(size).encode("utf-8"))
    last_activity = [time.time()]
    stall_event = threading.Event()
    stall_reason: List[Optional[str]] = [None]
    worker_thread = None
    watchdog = None
    k32 = None

    if os.name == "nt" and resolved_timeout and resolved_timeout > 0:
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        THREAD_ALL_ACCESS = 0x001F0003
        worker_thread = k32.OpenThread(
            THREAD_ALL_ACCESS, False, wintypes.DWORD(ctypes.windll.kernel32.GetCurrentThreadId())
        )

        def watchdog_fn() -> None:
            while not stall_event.wait(0.25):
                if time.time() - last_activity[0] > resolved_timeout:
                    stall_reason[0] = "stall"
                    if worker_thread is not None and k32 is not None:
                        try:
                            k32.CancelSynchronousIo(worker_thread)
                        except Exception:
                            pass
                    stall_event.set()
                    break

        watchdog = threading.Thread(target=watchdog_fn, daemon=True)
        watchdog.start()

    try:
        with open(lp, "rb") as f:
            if size <= chunk_size * 3:
                data = f.read()
                if data:
                    last_activity[0] = time.time()
                    h.update(data)
            else:
                h.update(f.read(chunk_size))
                last_activity[0] = time.time()
                f.seek(size // 2 - chunk_size // 2)
                h.update(f.read(chunk_size))
                last_activity[0] = time.time()
                f.seek(max(0, size - chunk_size))
                h.update(f.read(chunk_size))
                last_activity[0] = time.time()
    finally:
        stall_event.set()
        if watchdog is not None:
            watchdog.join(timeout=2.0)
        if worker_thread is not None:
            try:
                ctypes.windll.kernel32.CloseHandle(worker_thread)
            except Exception:
                pass
    if stall_reason[0] == "stall":
        raise FileStallTimeoutError(lp, resolved_timeout)
    return h.hexdigest()


def _run_stall_watchdog(
    k32: Any,
    worker_thread: Any,
    stall_event: threading.Event,
    stall_reason: List[Optional[str]],
    cancel_event: Optional[threading.Event],
    last_activity: List[float],
    resolved_timeout: float,
) -> None:
    while not stall_event.wait(0.25):
        if cancel_event is not None and cancel_event.is_set():
            stall_reason[0] = "cancel"
            stall_event.set()
            if worker_thread is not None and k32 is not None:
                try:
                    k32.CancelSynchronousIo(worker_thread)
                except Exception:
                    pass
            break
        if time.time() - last_activity[0] > resolved_timeout:
            stall_reason[0] = "stall"
            if worker_thread is not None and k32 is not None:
                try:
                    k32.CancelSynchronousIo(worker_thread)
                except Exception:
                    pass
            stall_event.set()
            break


def compute_full_sha256(
    filepath: str,
    cancel_event: Optional[threading.Event] = None,
    chunk_size: int = 4 * 1024 * 1024,
    progress_bytes_cb: Optional[Callable[[int], None]] = None,
    stall_timeout_sec: Optional[float] = None,
    drive_type: Optional[str] = None,
) -> Optional[str]:
    """Hash a file with byte-accurate progress and a per-file stall watchdog.

    ``progress_bytes_cb`` is invoked with the number of bytes just read (roughly
    every 16 MB chunk) so callers can compute byte-weighted progress instead of
    file-count progress that freezes on multi-gigabyte files.

    ``stall_timeout_sec`` starts a background watchdog: if zero bytes are read for
    longer than the timeout (bad sectors, sleeping USB, ...), the blocked ``ReadFile``
    syscall is cancelled on Windows via ``CancelSynchronousIo`` and
    :class:`FileStallTimeoutError` is raised so only this file is skipped.
    """
    lp = win_long_path(filepath)
    resolved_timeout = _resolve_stall_timeout(drive_type, stall_timeout_sec)

    h = hashlib.sha256()
    last_activity = [time.time()]
    stall_event = threading.Event()
    stall_reason: List[Optional[str]] = [None]
    worker_thread = None
    watchdog = None
    k32 = None

    if os.name == "nt" and resolved_timeout and resolved_timeout > 0:
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        THREAD_ALL_ACCESS = 0x001F0003
        worker_thread = k32.OpenThread(
            THREAD_ALL_ACCESS, False, wintypes.DWORD(ctypes.windll.kernel32.GetCurrentThreadId())
        )

        watchdog = threading.Thread(
            target=_run_stall_watchdog,
            args=(k32, worker_thread, stall_event, stall_reason, cancel_event, last_activity, resolved_timeout),
            daemon=True,
        )
        watchdog.start()

    try:
        with open(lp, "rb") as f:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return None
                try:
                    data = f.read(chunk_size)
                except OSError:
                    if stall_event.is_set():
                        if stall_reason[0] == "stall":
                            raise FileStallTimeoutError(lp, resolved_timeout)
                        return None
                    raise
                if not data:
                    break
                h.update(data)
                last_activity[0] = time.time()
                if progress_bytes_cb is not None:
                    progress_bytes_cb(len(data))
    finally:
        stall_event.set()
        if watchdog is not None:
            watchdog.join(timeout=2.0)
        if worker_thread is not None:
            try:
                ctypes.windll.kernel32.CloseHandle(worker_thread)
            except Exception:
                pass
    return h.hexdigest()


def compute_adaptive_timeouts(
    drive_info: Any,
    used_bytes: int,
    candidate_sha_bytes: int = 0,
    history_stats: Optional[Dict[str, Any]] = None,
    verification_mode: str = DEFAULT_VERIFICATION_MODE,
    smart_sha_max_bytes: int = DEFAULT_SMART_SHA_MAX_BYTES,
    candidate_groups: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """Compute scan/SHA stage timeouts proportional to drive size, used space, type
    and history. Never returns a hardcoded fixed whole-scan timeout.

    Scale inputs:
      1. used_bytes / total_bytes of the drive (a 10 TB drive with 7 TB used gets
         proportionally much more time than a 100 GB drive).
      2. drive_type (removable/external USB gets a conservative 15 MB/s floor;
         fixed internal gets 60 MB/s floor) and historical measured speed from
         scan_history if available, with a 2.5x safety multiplier.
      3. For SHA-256 verification, sha_stage_max_sec scales directly to the
         candidate bytes that actually require full SHA-256 under
         ``verification_mode`` and ``smart_sha_max_bytes``.

    Returns a dict with scan_timeout_sec, sha_stage_max_sec, stall_timeout_sec and
    human-readable fmt fields.
    """
    if isinstance(drive_info, dict):
        drive_type = str(drive_info.get("drive_type") or "removable").lower()
        total_bytes = int(drive_info.get("total_bytes") or 0)
        free_bytes = int(drive_info.get("free_bytes") or 0)
        di_used = int(drive_info.get("used_bytes", used_bytes) or used_bytes)
    else:
        drive_type = str(getattr(drive_info, "drive_type", "removable") or "removable").lower()
        total_bytes = int(getattr(drive_info, "total_bytes", 0) or 0)
        di_used = int(getattr(drive_info, "used_bytes", used_bytes) or used_bytes)

    used_bytes = max(0, int(used_bytes or di_used))
    total_bytes = max(0, int(total_bytes))

    mode = str(verification_mode or DEFAULT_VERIFICATION_MODE).strip()
    if mode not in VALID_VERIFICATION_MODES:
        mode = DEFAULT_VERIFICATION_MODE
    threshold = max(0, int(smart_sha_max_bytes or 0))

    if candidate_groups is not None:
        effective_sha_bytes = 0
        if mode != "quick_hash":
            for grp in candidate_groups:
                if not grp:
                    continue
                first = grp[0]
                gsize = int(getattr(first, "size", 0) if not isinstance(first, dict) else first.get("size", 0) or 0)
                if mode == "smart_hybrid" and gsize >= threshold:
                    continue
                for item in grp:
                    sha_val = getattr(item, "full_sha256", "") if not isinstance(item, dict) else item.get("full_sha256", "")
                    if sha_val:
                        continue
                    isize = int(getattr(item, "size", 0) if not isinstance(item, dict) else item.get("size", 0) or 0)
                    effective_sha_bytes += max(0, isize)
    elif mode == "quick_hash":
        effective_sha_bytes = 0
    else:
        effective_sha_bytes = max(0, int(candidate_sha_bytes or 0))

    is_removable = drive_type != "fixed"
    floor_bytes_per_sec = 15 * 1024 * 1024 if is_removable else 60 * 1024 * 1024

    measured_mbps = 0.0
    if history_stats:
        try:
            measured_mbps = float(history_stats.get("mb_per_sec") or 0.0)
        except (TypeError, ValueError):
            measured_mbps = 0.0

    if measured_mbps > 0:
        effective_bytes_per_sec = max(floor_bytes_per_sec, int((measured_mbps * 1e6) / 2.5))
    else:
        effective_bytes_per_sec = floor_bytes_per_sec

    # Indexing budget scales with used space plus metadata overhead per file.
    scan_timeout_sec = max(60.0, (used_bytes / effective_bytes_per_sec) * 1.5)
    scan_timeout_sec = min(scan_timeout_sec, 24.0 * 3600.0)

    # SHA-256 verification budget scales directly to candidate bytes requiring full SHA-256.
    if effective_sha_bytes == 0 and (mode == "quick_hash" or candidate_groups is not None):
        sha_stage_max_sec = 0.0
    else:
        sha_stage_max_sec = max(120.0, (effective_sha_bytes / effective_bytes_per_sec) * 2.5)
        sha_stage_max_sec = min(sha_stage_max_sec, 7.0 * 24.0 * 3600.0)

    stall_timeout_sec = 25.0 if drive_type == "fixed" else 45.0

    return {
        "drive_type": drive_type,
        "total_bytes": total_bytes,
        "used_bytes": used_bytes,
        "verification_mode": mode,
        "effective_sha_bytes": int(effective_sha_bytes),
        "floor_bytes_per_sec": int(floor_bytes_per_sec),
        "effective_bytes_per_sec": int(effective_bytes_per_sec),
        "measured_mbps": round(measured_mbps, 2),
        "scan_timeout_sec": round(scan_timeout_sec, 1),
        "scan_timeout_fmt": format_duration(scan_timeout_sec),
        "sha_stage_max_sec": round(sha_stage_max_sec, 1),
        "sha_stage_max_fmt": format_duration(sha_stage_max_sec),
        "stall_timeout_sec": stall_timeout_sec,
    }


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


# ---------------------------------------------------------------------------
# SQLite helpers & sharded catalog naming
# ---------------------------------------------------------------------------

class _ClosingConnection(sqlite3.Connection):
    """sqlite3.Connection whose context manager commits/rolls back AND closes."""

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            try:
                self.close()
            except Exception:
                pass


def open_sqlite_connection(db_path: str) -> sqlite3.Connection:
    """Open a WAL-mode SQLite connection that closes automatically on context exit."""
    conn = sqlite3.connect(db_path, timeout=30.0, factory=_ClosingConnection)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.DatabaseError:
        pass
    return conn


def format_serial_short(volume_serial: str) -> str:
    serial = (volume_serial or "").strip().upper()
    if len(serial) == 8:
        return f"{serial[:4]}-{serial[4:8]}"
    return serial


def sanitize_drive_label(label: str, volume_serial: str = "") -> str:
    raw = (label or "").strip()
    serial = (volume_serial or "").strip().upper()
    if raw and serial:
        raw_norm = raw.upper().replace("-", "")
        if raw_norm == serial.replace("-", ""):
            raw = ""
    cleaned = "".join(ch for ch in raw if ch.isalnum() or ch in (" ", "-", "_")).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = cleaned.strip("._- ")
    if len(cleaned) > 64:
        cleaned = cleaned[:64].rstrip("._- ")
    return cleaned or "Drive"


def _sqlite_total_size(db_path: str) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        p = db_path + suffix
        try:
            if os.path.isfile(p):
                total += os.path.getsize(p)
        except OSError:
            pass
    return total


def _remove_sqlite_files(db_path: str) -> bool:
    """Delete a SQLite file and any -wal/-shm sidecars with brief Windows retries."""
    removed_any = False
    for suffix in ("-wal", "-shm", ""):
        p = db_path + suffix
        if not os.path.exists(p):
            continue
        for attempt in range(5):
            try:
                os.remove(p)
                if suffix == "":
                    removed_any = True
                break
            except FileNotFoundError:
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
    return removed_any


def _checkpoint_and_clean_wal(db_path: str) -> None:
    if not os.path.isfile(db_path):
        return
    try:
        conn = sqlite3.connect(db_path, timeout=30.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    except Exception:
        pass


class CatalogDB:
    """Sharded SQLite persistence layer.

    * Central lightweight fleet/settings DB (``driveradar_fleet.db``):
      ``settings``, ``scan_history`` (plus ``fleet_drives``, ``batches``,
      ``operations``, ``operation_files`` managed by ``Orchestrator``).
    * Per-drive catalog shards (``<app_dir>/catalogs/Catalog_<SafeLabel>_<SerialShort>.db``):
      ``drives`` (single row per shard, without redundant ``tree_json``),
      ``files``, and ``folders``.
    """

    def __init__(self, db_path: str, catalogs_dir: Optional[str] = None):
        self.db_path = os.path.abspath(db_path)
        self.fleet_db_path = self.db_path
        self.app_dir = os.path.dirname(self.db_path)
        self.catalogs_dir = (
            os.path.abspath(catalogs_dir)
            if catalogs_dir
            else os.path.join(self.app_dir, "catalogs")
        )
        self._lock = threading.RLock()
        if self.app_dir:
            os.makedirs(self.app_dir, exist_ok=True)
        os.makedirs(self.catalogs_dir, exist_ok=True)

        # Auto-migrate legacy monolithic driveradar_catalog.db -> sharded layout.
        legacy_db = os.path.join(self.app_dir, "driveradar_catalog.db")
        if (
            os.path.isfile(legacy_db)
            and not os.path.isfile(self.fleet_db_path)
            and os.path.normcase(legacy_db) != os.path.normcase(self.fleet_db_path)
        ):
            self.migrate_legacy_catalog(legacy_db)

        self._init_db()

    # -- connections ------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        """Connect to the central lightweight fleet/settings DB."""
        return open_sqlite_connection(self.fleet_db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scan_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    volume_serial TEXT NOT NULL,
                    display_name TEXT DEFAULT '',
                    label TEXT DEFAULT '',
                    drive_type TEXT DEFAULT '',
                    used_bytes INTEGER DEFAULT 0,
                    file_count INTEGER DEFAULT 0,
                    folder_count INTEGER DEFAULT 0,
                    duration_sec REAL DEFAULT 0.0,
                    files_per_sec REAL DEFAULT 0.0,
                    mb_per_sec REAL DEFAULT 0.0,
                    timed_out INTEGER DEFAULT 0,
                    scanned_at TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_scan_history_serial ON scan_history(volume_serial, id)"
            )

    def _init_shard_schema(self, conn: sqlite3.Connection) -> None:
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
                last_scan_duration_sec REAL DEFAULT 0.0,
                last_scan_at TEXT DEFAULT '',
                tree_map TEXT DEFAULT '',
                scan_errors TEXT DEFAULT '[]',
                scan_state TEXT DEFAULT 'complete',
                checkpoint_json TEXT DEFAULT '{}',
                skip_auto_sha INTEGER DEFAULT 0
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
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_size ON files(size)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_quick ON files(size, quick_hash)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_sha ON files(full_sha256)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_vol ON files(volume_serial)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_name ON files(name)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_folders_vol ON folders(volume_serial)")

        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(drives)").fetchall()
        }
        if "last_scan_duration_sec" not in existing:
            conn.execute("ALTER TABLE drives ADD COLUMN last_scan_duration_sec REAL DEFAULT 0.0")
        if "scan_state" not in existing:
            conn.execute("ALTER TABLE drives ADD COLUMN scan_state TEXT DEFAULT 'complete'")
        if "checkpoint_json" not in existing:
            conn.execute("ALTER TABLE drives ADD COLUMN checkpoint_json TEXT DEFAULT '{}'")
        if "skip_auto_sha" not in existing:
            conn.execute("ALTER TABLE drives ADD COLUMN skip_auto_sha INTEGER DEFAULT 0")

    def _shard_filename(self, volume_serial: str, label: str = "") -> str:
        serial = (volume_serial or "").strip().upper()
        safe = sanitize_drive_label(label, serial)
        short = format_serial_short(serial)
        return f"Catalog_{safe}_{short}.db"

    def _find_shard_path(self, volume_serial: str) -> Optional[str]:
        """Locate an existing shard file for ``volume_serial`` regardless of label changes."""
        serial = (volume_serial or "").strip().upper()
        if not serial or not os.path.isdir(self.catalogs_dir):
            return None
        short = format_serial_short(serial)
        suffix = f"_{short}.db"
        suffix_low = suffix.lower()
        exact_names = {f"{serial}.db".lower(), f"{short}.db".lower()}
        candidates: List[str] = []
        try:
            for fn in os.listdir(self.catalogs_dir):
                low = fn.lower()
                if not low.endswith(".db"):
                    continue
                if low in exact_names or (low.startswith("catalog_") and low.endswith(suffix_low)):
                    full = os.path.join(self.catalogs_dir, fn)
                    if os.path.isfile(full):
                        candidates.append(full)
        except OSError:
            return None
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        # Prefer the most recently modified matching shard.
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        return candidates[0]

    def _list_shard_paths(self) -> List[str]:
        if not os.path.isdir(self.catalogs_dir):
            return []
        paths: List[str] = []
        try:
            for fn in sorted(os.listdir(self.catalogs_dir)):
                if fn.lower().endswith(".db"):
                    full = os.path.join(self.catalogs_dir, fn)
                    if os.path.isfile(full):
                        paths.append(full)
        except OSError:
            return []
        return paths

    def _resolve_shard_path(
        self,
        volume_serial: str,
        label: str = "",
        create: bool = False,
    ) -> Optional[str]:
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return None
        existing = self._find_shard_path(serial)
        if existing:
            return existing
        if not create:
            return None
        os.makedirs(self.catalogs_dir, exist_ok=True)
        return os.path.join(self.catalogs_dir, self._shard_filename(serial, label))

    def _connect_shard(
        self,
        volume_serial: str,
        label: str = "",
        create: bool = True,
    ) -> sqlite3.Connection:
        path = self._resolve_shard_path(volume_serial, label=label, create=create)
        if not path:
            raise FileNotFoundError(f"No catalog shard found for volume_serial={volume_serial}")
        conn = open_sqlite_connection(path)
        if create:
            self._init_shard_schema(conn)
        return conn

    def rename_drive_shard(self, volume_serial: str, new_label: str) -> Optional[str]:
        """Safely rename a drive's shard ``.db`` file when its label/nickname changes."""
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return None
        with self._lock:
            existing = self._find_shard_path(serial)
            if not existing:
                return None
            new_name = self._shard_filename(serial, new_label)
            target = os.path.join(self.catalogs_dir, new_name)
            if os.path.normcase(existing) == os.path.normcase(target) and os.path.basename(existing) == new_name:
                return existing
            _checkpoint_and_clean_wal(existing)
            if os.path.exists(target) and os.path.normcase(existing) != os.path.normcase(target):
                # Avoid clobbering a different file unexpectedly; remove stale empty duplicate only.
                return existing
            for attempt in range(5):
                try:
                    os.replace(existing, target)
                    # Clean up any leftover -wal/-shm files at the old path.
                    for suffix in ("-wal", "-shm"):
                        side = existing + suffix
                        if os.path.exists(side):
                            try:
                                os.remove(side)
                            except OSError:
                                pass
                    return target
                except PermissionError:
                    if attempt == 4:
                        return existing
                    time.sleep(0.05 * (attempt + 1))
        return existing

    # -- legacy migration -------------------------------------------------
    def migrate_legacy_catalog(self, legacy_db_path: str) -> Dict[str, Any]:
        """Auto-migrate monolithic ``driveradar_catalog.db`` into fleet DB + per-drive shards.

        Drops redundant ``tree_json`` blobs while keeping ``tree_map``, ``folders``,
        ``files``, settings, fleet registry, scan history, and execution batches.
        Renames the legacy file to ``<legacy_db_path>.migrated.bak`` on success.
        """
        summary: Dict[str, Any] = {
            "migrated": False,
            "legacy_path": legacy_db_path,
            "backup_path": legacy_db_path + ".migrated.bak",
            "shards_created": 0,
            "files_migrated": 0,
        }
        if not os.path.isfile(legacy_db_path):
            return summary

        self._init_db()
        os.makedirs(self.catalogs_dir, exist_ok=True)

        def table_exists(conn: sqlite3.Connection, name: str) -> bool:
            r = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (name,)
            ).fetchone()
            return r is not None

        def table_cols(conn: sqlite3.Connection, name: str) -> List[str]:
            return [r["name"] for r in conn.execute(f"PRAGMA table_info({name})").fetchall()]

        try:
            src_uri = f"file:{urllib.parse.quote(os.path.abspath(legacy_db_path))}?mode=ro"
            try:
                src = sqlite3.connect(src_uri, uri=True, timeout=30.0)
            except sqlite3.OperationalError:
                src = sqlite3.connect(legacy_db_path, timeout=30.0)
            src.row_factory = sqlite3.Row
            try:
                global_tables = [
                    "settings",
                    "fleet_drives",
                    "scan_history",
                    "batches",
                    "operations",
                    "operation_files",
                ]
                fleet_labels: Dict[str, str] = {}
                with self._connect() as dst:
                    # Ensure Orchestrator tables exist on fleet DB so copied rows land cleanly.
                    dst.execute(
                        """
                        CREATE TABLE IF NOT EXISTS fleet_drives (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            display_name TEXT NOT NULL UNIQUE,
                            volume_serial TEXT UNIQUE,
                            label TEXT DEFAULT '',
                            total_bytes INTEGER DEFAULT 0,
                            free_bytes INTEGER DEFAULT 0,
                            mapped_at TEXT DEFAULT '',
                            last_seen_at TEXT DEFAULT '',
                            last_scan_at TEXT DEFAULT '',
                            file_count INTEGER DEFAULT 0,
                            total_indexed_bytes INTEGER DEFAULT 0
                        )
                        """
                    )
                    dst.execute(
                        """
                        CREATE TABLE IF NOT EXISTS batches (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            phase TEXT NOT NULL DEFAULT 'A',
                            batch_type TEXT NOT NULL DEFAULT 'single',
                            required_serials TEXT NOT NULL DEFAULT '[]',
                            status TEXT NOT NULL DEFAULT 'pending',
                            created_at TEXT DEFAULT '',
                            started_at TEXT DEFAULT '',
                            completed_at TEXT DEFAULT '',
                            manifest_path TEXT DEFAULT '',
                            last_error TEXT DEFAULT ''
                        )
                        """
                    )
                    dst.execute(
                        """
                        CREATE TABLE IF NOT EXISTS operations (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            batch_id INTEGER NOT NULL,
                            action_type TEXT NOT NULL,
                            payload TEXT NOT NULL DEFAULT '{}',
                            status TEXT NOT NULL DEFAULT 'pending',
                            result TEXT NOT NULL DEFAULT '{}',
                            error TEXT DEFAULT '',
                            quarantine_timestamp TEXT DEFAULT '',
                            expanded INTEGER DEFAULT 0,
                            created_at TEXT DEFAULT '',
                            completed_at TEXT DEFAULT ''
                        )
                        """
                    )
                    dst.execute(
                        """
                        CREATE TABLE IF NOT EXISTS operation_files (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            op_id INTEGER NOT NULL,
                            seq INTEGER DEFAULT 0,
                            source_drive TEXT DEFAULT '',
                            source_rel TEXT DEFAULT '',
                            source_path TEXT DEFAULT '',
                            dest_drive TEXT DEFAULT '',
                            dest_rel TEXT DEFAULT '',
                            dest_path TEXT DEFAULT '',
                            quarantine_path TEXT DEFAULT '',
                            size INTEGER DEFAULT 0,
                            expected_sha256 TEXT DEFAULT '',
                            status TEXT DEFAULT 'pending',
                            copy_done INTEGER DEFAULT 0,
                            verify_done INTEGER DEFAULT 0,
                            quarantine_done INTEGER DEFAULT 0,
                            error TEXT DEFAULT '',
                            updated_at TEXT DEFAULT ''
                        )
                        """
                    )
                    dst.execute("CREATE INDEX IF NOT EXISTS idx_ops_batch ON operations(batch_id)")
                    dst.execute("CREATE INDEX IF NOT EXISTS idx_opfiles_op ON operation_files(op_id)")

                    for tbl in global_tables:
                        if not table_exists(src, tbl):
                            continue
                        src_cols = table_cols(src, tbl)
                        dst_cols = table_cols(dst, tbl)
                        common = [c for c in src_cols if c in dst_cols]
                        if not common:
                            continue
                        cols_sql = ", ".join(common)
                        ph_sql = ", ".join("?" for _ in common)
                        rows = src.execute(f"SELECT {cols_sql} FROM {tbl}").fetchall()
                        if rows:
                            dst.executemany(
                                f"INSERT OR REPLACE INTO {tbl} ({cols_sql}) VALUES ({ph_sql})",
                                [tuple(r) for r in rows],
                            )

                    if table_exists(dst, "fleet_drives"):
                        for fr in dst.execute("SELECT volume_serial, display_name, label FROM fleet_drives").fetchall():
                            s = (fr["volume_serial"] or "").strip().upper()
                            if s:
                                fleet_labels[s] = (fr["display_name"] or fr["label"] or "").strip()

                # Split per-drive data into individual shards (dropping redundant tree_json).
                migrated_serials: Set[str] = set()
                drive_rows = src.execute("SELECT * FROM drives").fetchall() if table_exists(src, "drives") else []
                has_files = table_exists(src, "files")
                has_folders = table_exists(src, "folders")
                src_drive_cols = table_cols(src, "drives") if table_exists(src, "drives") else []
                src_file_cols = table_cols(src, "files") if has_files else []
                src_folder_cols = table_cols(src, "folders") if has_folders else []

                for drow in drive_rows:
                    d_dict = dict(drow)
                    serial = (d_dict.get("volume_serial") or "").strip().upper()
                    if not serial:
                        continue
                    migrated_serials.add(serial)
                    shard_label = fleet_labels.get(serial) or d_dict.get("label") or ""
                    shard_path = os.path.join(self.catalogs_dir, self._shard_filename(serial, shard_label))
                    with open_sqlite_connection(shard_path) as sconn:
                        self._init_shard_schema(sconn)
                        dst_drive_cols = table_cols(sconn, "drives")
                        # Explicitly drop tree_json during migration.
                        common_d = [c for c in src_drive_cols if c in dst_drive_cols and c != "tree_json"]
                        vals = [d_dict.get(c) for c in common_d]
                        if "volume_serial" in common_d:
                            vals[common_d.index("volume_serial")] = serial
                        sconn.execute(
                            f"INSERT OR REPLACE INTO drives ({', '.join(common_d)}) "
                            f"VALUES ({', '.join('?' for _ in common_d)})",
                            vals,
                        )
                        if has_files:
                            dst_file_cols = [c for c in table_cols(sconn, "files") if c != "id"]
                            common_f = [c for c in src_file_cols if c in dst_file_cols]
                            if common_f:
                                cur = src.execute(
                                    f"SELECT {', '.join(common_f)} FROM files WHERE upper(volume_serial) = ?",
                                    (serial,),
                                )
                                ins_sql = (
                                    f"INSERT OR REPLACE INTO files ({', '.join(common_f)}) "
                                    f"VALUES ({', '.join('?' for _ in common_f)})"
                                )
                                while True:
                                    batch = cur.fetchmany(5000)
                                    if not batch:
                                        break
                                    sconn.executemany(ins_sql, [tuple(r) for r in batch])
                                    summary["files_migrated"] += len(batch)
                        if has_folders:
                            dst_fo_cols = [c for c in table_cols(sconn, "folders") if c != "id"]
                            common_fo = [c for c in src_folder_cols if c in dst_fo_cols]
                            if common_fo:
                                fo_rows = src.execute(
                                    f"SELECT {', '.join(common_fo)} FROM folders WHERE upper(volume_serial) = ?",
                                    (serial,),
                                ).fetchall()
                                if fo_rows:
                                    sconn.executemany(
                                        f"INSERT OR REPLACE INTO folders ({', '.join(common_fo)}) "
                                        f"VALUES ({', '.join('?' for _ in common_fo)})",
                                        [tuple(r) for r in fo_rows],
                                    )
                    summary["shards_created"] += 1

                # Handle any orphan files/folders whose volume_serial had no row in drives.
                orphan_serials: Set[str] = set()
                if has_files:
                    for r in src.execute("SELECT DISTINCT upper(volume_serial) FROM files").fetchall():
                        if r[0] and r[0] not in migrated_serials:
                            orphan_serials.add(r[0])
                for serial in sorted(orphan_serials):
                    shard_label = fleet_labels.get(serial) or ""
                    shard_path = os.path.join(self.catalogs_dir, self._shard_filename(serial, shard_label))
                    with open_sqlite_connection(shard_path) as sconn:
                        self._init_shard_schema(sconn)
                        sconn.execute(
                            "INSERT OR IGNORE INTO drives (volume_serial, label) VALUES (?, ?)",
                            (serial, shard_label),
                        )
                        dst_file_cols = [c for c in table_cols(sconn, "files") if c != "id"]
                        common_f = [c for c in src_file_cols if c in dst_file_cols]
                        if common_f:
                            cur = src.execute(
                                f"SELECT {', '.join(common_f)} FROM files WHERE upper(volume_serial) = ?",
                                (serial,),
                            )
                            ins_sql = (
                                f"INSERT OR REPLACE INTO files ({', '.join(common_f)}) "
                                f"VALUES ({', '.join('?' for _ in common_f)})"
                            )
                            while True:
                                batch = cur.fetchmany(5000)
                                if not batch:
                                    break
                                sconn.executemany(ins_sql, [tuple(r) for r in batch])
                                summary["files_migrated"] += len(batch)
                    summary["shards_created"] += 1
            finally:
                src.close()

            # Rename legacy monolithic file to .migrated.bak after full commit.
            bak_path = legacy_db_path + ".migrated.bak"
            if os.path.exists(bak_path):
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                bak_path = f"{legacy_db_path}.{stamp}.migrated.bak"
            os.replace(legacy_db_path, bak_path)
            for suffix in ("-wal", "-shm"):
                side = legacy_db_path + suffix
                if os.path.exists(side):
                    try:
                        os.remove(side)
                    except OSError:
                        pass
            summary["migrated"] = True
            summary["backup_path"] = bak_path
            return summary
        except Exception:
            # Roll back partial fleet DB so next startup can retry cleanly.
            try:
                _remove_sqlite_files(self.fleet_db_path)
            except Exception:
                pass
            raise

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
        serial = str(drive_record["volume_serial"]).strip().upper()
        label = drive_record.get("label", "") or ""
        now_iso = datetime.now().isoformat()
        with self._lock, self._connect_shard(serial, label=label, create=True) as conn:
            conn.execute("DELETE FROM files WHERE volume_serial = ?", (serial,))
            conn.execute("DELETE FROM folders WHERE volume_serial = ?", (serial,))
            conn.execute(
                """
                INSERT INTO drives (
                    volume_serial, label, mount_point, root_path, total_bytes, free_bytes,
                    filesystem, drive_type, file_count, total_indexed_bytes,
                    quick_hashed_count, full_sha_count, last_scan_duration_sec,
                    last_scan_at, tree_map, scan_errors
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
                    last_scan_duration_sec = excluded.last_scan_duration_sec,
                    last_scan_at = excluded.last_scan_at,
                    tree_map = excluded.tree_map,
                    scan_errors = excluded.scan_errors
                """,
                (
                    serial,
                    label,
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
                    float(drive_record.get("last_scan_duration_sec", 0.0) or 0.0),
                    drive_record.get("last_scan_at", now_iso),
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

    def upsert_files_checkpoint(
        self,
        drive_record_partial: Dict,
        files_batch: List[IndexedFile],
        tree_json: str = "",
        tree_map: str = "",
        folders: Optional[List[Dict]] = None,
    ) -> None:
        """Upsert a batch of indexed files and refresh the drive shard atomically.

        ``tree_json`` is accepted for backward signature compatibility and ignored
        so shards never store multi-megabyte redundant JSON blobs.
        """
        serial = str(drive_record_partial.get("volume_serial", "")).strip().upper()
        label = drive_record_partial.get("label", "") or ""
        now_iso = datetime.now().isoformat()
        scan_state = str(drive_record_partial.get("scan_state", "in_progress"))
        cj = drive_record_partial.get("checkpoint_json", {})
        checkpoint_json = cj if isinstance(cj, str) else json.dumps(cj, ensure_ascii=False)
        with self._lock, self._connect_shard(serial, label=label, create=True) as conn:
            conn.execute(
                """
                INSERT INTO drives (
                    volume_serial, label, mount_point, root_path, total_bytes, free_bytes,
                    filesystem, drive_type, file_count, total_indexed_bytes,
                    quick_hashed_count, full_sha_count, last_scan_duration_sec,
                    last_scan_at, tree_map, scan_errors,
                    scan_state, checkpoint_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    last_scan_duration_sec = excluded.last_scan_duration_sec,
                    last_scan_at = excluded.last_scan_at,
                    tree_map = excluded.tree_map,
                    scan_errors = COALESCE(NULLIF(drives.scan_errors, ''), excluded.scan_errors),
                    scan_state = excluded.scan_state,
                    checkpoint_json = excluded.checkpoint_json
                """,
                (
                    serial,
                    label,
                    drive_record_partial.get("mount_point", ""),
                    drive_record_partial.get("root_path", ""),
                    int(drive_record_partial.get("total_bytes", 0) or 0),
                    int(drive_record_partial.get("free_bytes", 0) or 0),
                    drive_record_partial.get("filesystem", ""),
                    drive_record_partial.get("drive_type", ""),
                    int(drive_record_partial.get("file_count", 0) or 0),
                    int(drive_record_partial.get("total_indexed_bytes", 0) or 0),
                    int(drive_record_partial.get("quick_hashed_count", 0) or 0),
                    int(drive_record_partial.get("full_sha_count", 0) or 0),
                    float(drive_record_partial.get("last_scan_duration_sec", 0.0) or 0.0),
                    drive_record_partial.get("last_scan_at", now_iso),
                    drive_record_partial.get("tree_map", tree_map) or "",
                    json.dumps(drive_record_partial.get("scan_errors", []) or [], ensure_ascii=False),
                    scan_state,
                    checkpoint_json,
                ),
            )
            if files_batch:
                conn.executemany(
                    """
                    INSERT INTO files (
                        volume_serial, rel_path, full_path, name, ext, size, mtime,
                        quick_hash, full_sha256, indexed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(volume_serial, rel_path) DO UPDATE SET
                        full_path = excluded.full_path,
                        name = excluded.name,
                        ext = excluded.ext,
                        size = excluded.size,
                        mtime = excluded.mtime,
                        quick_hash = excluded.quick_hash,
                        full_sha256 = excluded.full_sha256,
                        indexed_at = excluded.indexed_at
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
                        for f in files_batch
                    ],
                )
            if folders is not None:
                conn.execute("DELETE FROM folders WHERE volume_serial = ?", (serial,))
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
            # Counters reflect every row currently present, including earlier chunks.
            conn.execute(
                """
                UPDATE drives SET
                    file_count = (SELECT COUNT(*) FROM files WHERE volume_serial = drives.volume_serial),
                    total_indexed_bytes = COALESCE((SELECT SUM(size) FROM files WHERE volume_serial = drives.volume_serial), 0),
                    quick_hashed_count = (SELECT COUNT(*) FROM files WHERE volume_serial = drives.volume_serial AND quick_hash <> ''),
                    full_sha_count = (SELECT COUNT(*) FROM files WHERE volume_serial = drives.volume_serial AND full_sha256 <> '')
                WHERE volume_serial = ?
                """,
                (serial,),
            )

    def get_drive_db_info(self, volume_serial: str) -> Dict[str, Any]:
        """Return shard file metadata for ``volume_serial``."""
        serial = (volume_serial or "").strip().upper()
        path = self._find_shard_path(serial) if serial else None
        if not path or not os.path.isfile(path):
            return {
                "db_path": "",
                "db_filename": "",
                "db_size_bytes": 0,
                "db_size_fmt": format_size(0),
            }
        size = _sqlite_total_size(path)
        return {
            "db_path": path,
            "db_filename": os.path.basename(path),
            "db_size_bytes": int(size),
            "db_size_fmt": format_size(size),
        }

    def list_drives(self) -> List[Dict]:
        result: List[Dict] = []
        for path in self._list_shard_paths():
            try:
                with open_sqlite_connection(path) as conn:
                    rows = conn.execute("SELECT * FROM drives").fetchall()
            except sqlite3.DatabaseError:
                continue
            for row in rows:
                d = dict(row)
                try:
                    d["scan_errors"] = json.loads(d.get("scan_errors") or "[]")
                except Exception:
                    d["scan_errors"] = []
                size = _sqlite_total_size(path)
                d["db_path"] = path
                d["db_filename"] = os.path.basename(path)
                d["db_size_bytes"] = int(size)
                d["db_size_fmt"] = format_size(size)
                result.append(d)
        result.sort(key=lambda d: (d.get("last_scan_at") or "", d.get("volume_serial") or ""), reverse=True)
        return result

    def get_drive(self, volume_serial: str) -> Optional[Dict]:
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return None
        path = self._find_shard_path(serial)
        if not path:
            return None
        try:
            with open_sqlite_connection(path) as conn:
                row = conn.execute(
                    "SELECT * FROM drives WHERE volume_serial = ?", (serial,)
                ).fetchone()
        except sqlite3.DatabaseError:
            return None
        if row is None:
            return None
        d = dict(row)
        try:
            d["scan_errors"] = json.loads(d.get("scan_errors") or "[]")
        except Exception:
            d["scan_errors"] = []
        size = _sqlite_total_size(path)
        d["db_path"] = path
        d["db_filename"] = os.path.basename(path)
        d["db_size_bytes"] = int(size)
        d["db_size_fmt"] = format_size(size)
        return d

    def set_drive_scan_state(self, volume_serial: str, scan_state: str) -> None:
        serial = (volume_serial or "").strip().upper()
        if not serial or not scan_state:
            return
        path = self._find_shard_path(serial)
        if not path:
            return
        with self._lock, open_sqlite_connection(path) as conn:
            conn.execute(
                "UPDATE drives SET scan_state = ? WHERE volume_serial = ?",
                (str(scan_state), serial),
            )

    def recover_stale_in_progress_drives(self) -> int:
        """Heal drives left in ``scan_state='in_progress'`` from a previous run."""
        healed = 0
        for path in self._list_shard_paths():
            try:
                with self._lock, open_sqlite_connection(path) as conn:
                    rows = conn.execute(
                        "SELECT volume_serial, file_count, checkpoint_json FROM drives WHERE scan_state = 'in_progress'"
                    ).fetchall()
                    for row in rows:
                        serial = row["volume_serial"]
                        new_state = "incomplete"
                        try:
                            cj = json.loads(row["checkpoint_json"] or "{}")
                        except Exception:
                            cj = {}
                        if isinstance(cj, dict):
                            done = int(cj.get("done") or 0)
                            total = int(cj.get("total") or 0)
                            if total > 0 and done >= total:
                                new_state = "complete"
                        conn.execute(
                            "UPDATE drives SET scan_state = ? WHERE volume_serial = ?",
                            (new_state, serial),
                        )
                        healed += 1
            except sqlite3.DatabaseError:
                continue
        return healed

    def set_drive_skip_auto_sha(self, volume_serial: str, skip: bool) -> None:
        """Persist per-drive opt-out of automatic full SHA-256 verification."""
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return
        path = self._find_shard_path(serial)
        if not path:
            return
        with self._lock, open_sqlite_connection(path) as conn:
            row = conn.execute(
                "SELECT volume_serial FROM drives WHERE volume_serial = ?", (serial,)
            ).fetchone()
            if row is None:
                return
            conn.execute(
                "UPDATE drives SET skip_auto_sha = ? WHERE volume_serial = ?",
                (1 if skip else 0, serial),
            )

    def delete_drive_catalog(self, volume_serial: str) -> bool:
        """Delete a drive's shard ``.db`` file (and ``-wal``/``-shm``) to reclaim 100% disk space.

        Also removes its row from ``fleet_drives`` if present and bound to this serial.
        """
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return False
        deleted = False
        with self._lock:
            short = format_serial_short(serial)
            suffix_low = f"_{short}.db".lower()
            exact_low = {f"{serial}.db".lower(), f"{short}.db".lower()}
            targets: List[str] = []
            if os.path.isdir(self.catalogs_dir):
                for fn in os.listdir(self.catalogs_dir):
                    low = fn.lower()
                    if low.endswith(".db") and (
                        low in exact_low or (low.startswith("catalog_") and low.endswith(suffix_low))
                    ):
                        full = os.path.join(self.catalogs_dir, fn)
                        if os.path.isfile(full):
                            targets.append(full)
            for target in targets:
                if _remove_sqlite_files(target):
                    deleted = True
            # Remove stale fleet_drives entry bound to this serial so offline deleted
            # drives don't linger with phantom indexed counts.
            try:
                with self._connect() as conn:
                    has_fleet = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fleet_drives'"
                    ).fetchone()
                    if has_fleet:
                        conn.execute(
                            "DELETE FROM fleet_drives WHERE upper(volume_serial) = ?",
                            (serial,),
                        )
            except sqlite3.DatabaseError:
                pass
        return deleted

    def delete_drive(self, volume_serial: str) -> None:
        self.delete_drive_catalog(volume_serial)

    def get_files(self, volume_serial: Optional[str] = None) -> List[IndexedFile]:
        if volume_serial is not None:
            serial = (volume_serial or "").strip().upper()
            path = self._find_shard_path(serial)
            shard_paths = [path] if path else []
        else:
            serial = None
            shard_paths = self._list_shard_paths()

        out: List[IndexedFile] = []
        prot = DEFAULT_PROTECTED_EXTS
        splitext = os.path.splitext
        for sp in shard_paths:
            query = (
                "SELECT f.id, f.volume_serial, f.rel_path, f.full_path, f.name, f.ext, "
                "f.size, f.mtime, f.quick_hash, f.full_sha256, COALESCE(d.label, '') "
                "FROM files f LEFT JOIN drives d ON d.volume_serial = f.volume_serial"
            )
            params: Tuple = ()
            if serial is not None:
                query += " WHERE f.volume_serial = ?"
                params = (serial,)
            query += " ORDER BY f.volume_serial, f.rel_path"
            try:
                conn = sqlite3.connect(sp, timeout=30.0)
                try:
                    rows = conn.execute(query, params).fetchall()
                finally:
                    conn.close()
            except sqlite3.DatabaseError:
                continue
            for fid, vol, rel, full, name, raw_ext, size, mtime, qh, fh, dlabel in rows:
                ext = raw_ext or splitext(name)[1].lower()
                out.append(
                    IndexedFile(
                        file_id=fid,
                        volume_serial=vol,
                        rel_path=rel,
                        full_path=full,
                        name=name,
                        ext=ext,
                        size=int(size),
                        mtime=float(mtime),
                        quick_hash=qh or "",
                        full_sha256=fh or "",
                        is_protected=ext in prot,
                        drive_label=dlabel or "",
                    )
                )
        if volume_serial is None and len(shard_paths) > 1:
            out.sort(key=lambda f: (f.volume_serial, f.rel_path))
        return out

    def update_full_sha256(
        self,
        volume_serial: str,
        file_id: int = 0,
        full_sha256: str = "",
        rel_path: str = "",
    ) -> bool:
        """Persist a verified full SHA-256 hash inside the exact drive shard.

        ``file_id`` is only unique *within* one per-drive shard (row ids restart at
        1 in every ``Catalog_*.db``), so the volume serial must always select the
        shard and every ``UPDATE`` must be constrained by it. ``rel_path`` is the
        authoritative fallback when the row id drifted (re-index / resume).
        Returns ``True`` when a row was updated and committed.
        """
        # Backward compatibility: legacy call style update_full_sha256(file_id, sha, ...)
        if isinstance(volume_serial, int) and not isinstance(volume_serial, bool):
            legacy_id = int(volume_serial)
            legacy_sha = str(file_id or "")
            legacy_serial = str(full_sha256 or "").strip().upper()
            legacy_rel = str(rel_path or "")
            volume_serial = legacy_serial  # type: ignore[assignment]
            file_id = legacy_id  # type: ignore[assignment]
            full_sha256 = legacy_sha  # type: ignore[assignment]
            rel_path = legacy_rel  # type: ignore[assignment]

        sha = str(full_sha256 or "").strip()
        if not sha:
            return False
        try:
            fid = int(file_id or 0)
        except (TypeError, ValueError):
            fid = 0
        rel = str(rel_path or "").replace("\\", "/").strip()
        serial = str(volume_serial or "").strip().upper()
        if not serial or (fid <= 0 and not rel):
            return False

        path = self._find_shard_path(serial)
        if not path:
            return False
        updated = False
        with self._lock:
            with open_sqlite_connection(path) as conn:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                except sqlite3.DatabaseError:
                    pass
                if fid > 0:
                    cur = conn.execute(
                        "UPDATE files SET full_sha256 = ? "
                        "WHERE id = ? AND volume_serial = ? AND (full_sha256 = '' OR full_sha256 IS NULL)",
                        (sha, fid, serial),
                    )
                    updated = cur.rowcount > 0
                    if not updated:
                        # Row already had a hash (resume) or id drifted: still make
                        # sure the canonical value is stored for this exact row.
                        cur = conn.execute(
                            "UPDATE files SET full_sha256 = ? WHERE id = ? AND volume_serial = ?",
                            (sha, fid, serial),
                        )
                        updated = cur.rowcount > 0
                if not updated and rel:
                    cur = conn.execute(
                        "UPDATE files SET full_sha256 = ? "
                        "WHERE volume_serial = ? AND rel_path = ? COLLATE NOCASE",
                        (sha, serial, rel),
                    )
                    updated = cur.rowcount > 0
                conn.execute(
                    "UPDATE drives SET full_sha_count = "
                    "(SELECT COUNT(*) FROM files WHERE volume_serial = ? AND full_sha256 <> '') "
                    "WHERE volume_serial = ?",
                    (serial, serial),
                )
                conn.commit()
        return updated

    def get_folders(self, volume_serial: Optional[str] = None) -> List[Dict]:
        if volume_serial is not None:
            serial = (volume_serial or "").strip().upper()
            path = self._find_shard_path(serial)
            shard_paths = [path] if path else []
        else:
            serial = None
            shard_paths = self._list_shard_paths()

        out: List[Dict] = []
        for sp in shard_paths:
            query = "SELECT * FROM folders"
            params: Tuple = ()
            if serial is not None:
                query += " WHERE volume_serial = ?"
                params = (serial,)
            query += " ORDER BY volume_serial, depth, rel_path"
            try:
                with open_sqlite_connection(sp) as conn:
                    rows = conn.execute(query, params).fetchall()
                    out.extend(dict(r) for r in rows)
            except sqlite3.DatabaseError:
                continue
        if volume_serial is None and len(shard_paths) > 1:
            out.sort(key=lambda r: (r.get("volume_serial") or "", int(r.get("depth", 0) or 0), r.get("rel_path") or ""))
        return out

    def get_tree_map(self, volume_serial: str, calendar: Optional[str] = None) -> str:
        drive = self.get_drive(volume_serial)
        if not drive:
            return ""
        if calendar:
            folder_rows = self.get_folders(volume_serial)
            if folder_rows:
                try:
                    root = mapper.tree_from_folder_records(folder_rows)
                    if root is not None:
                        rendered = mapper.render_tree(root, calendar=calendar)
                        if rendered:
                            return rendered
                except Exception:
                    pass
        return drive.get("tree_map", "") or ""

    # -- maintenance / storage inspection ---------------------------------
    def get_db_stats(self) -> Dict[str, Any]:
        """Return size breakdown for central fleet DB and every per-drive catalog shard."""
        fleet_bytes = _sqlite_total_size(self.fleet_db_path)
        shards: List[Dict[str, Any]] = []
        catalogs_total = 0
        for path in self._list_shard_paths():
            size = _sqlite_total_size(path)
            catalogs_total += size
            serial = ""
            label = ""
            file_count = 0
            try:
                with open_sqlite_connection(path) as conn:
                    row = conn.execute(
                        "SELECT volume_serial, label, file_count FROM drives LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        serial = (row["volume_serial"] or "").strip().upper()
                        label = row["label"] or ""
                        file_count = int(row["file_count"] or 0)
            except sqlite3.DatabaseError:
                pass
            shards.append(
                {
                    "volume_serial": serial,
                    "serial_short": format_serial_short(serial) if serial else "",
                    "label": label,
                    "db_path": path,
                    "db_filename": os.path.basename(path),
                    "db_size_bytes": int(size),
                    "db_size_fmt": format_size(size),
                    "file_count": file_count,
                }
            )
        shards.sort(key=lambda s: (-int(s["db_size_bytes"]), s["db_filename"].lower()))
        total_bytes = fleet_bytes + catalogs_total
        return {
            "fleet_db_path": self.fleet_db_path,
            "fleet_db_filename": os.path.basename(self.fleet_db_path),
            "fleet_db_size_bytes": int(fleet_bytes),
            "fleet_db_size_fmt": format_size(fleet_bytes),
            "catalogs_dir": self.catalogs_dir,
            "catalog_count": len(shards),
            "catalogs_total_bytes": int(catalogs_total),
            "catalogs_total_fmt": format_size(catalogs_total),
            "total_bytes": int(total_bytes),
            "total_fmt": format_size(total_bytes),
            "drives": shards,
        }

    def vacuum_all(self) -> Dict[str, Any]:
        """Run ``PRAGMA optimize`` and ``VACUUM`` across fleet DB and all drive shards."""
        targets = [self.fleet_db_path] + self._list_shard_paths()
        before_bytes = sum(_sqlite_total_size(p) for p in targets if os.path.isfile(p))
        compacted = 0
        with self._lock:
            for p in targets:
                if not os.path.isfile(p):
                    continue
                try:
                    conn = sqlite3.connect(p, timeout=30.0, isolation_level=None)
                    try:
                        conn.execute("PRAGMA optimize")
                        conn.execute("VACUUM")
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    finally:
                        conn.close()
                    compacted += 1
                except sqlite3.DatabaseError:
                    continue
        after_bytes = sum(_sqlite_total_size(p) for p in targets if os.path.isfile(p))
        saved = max(0, before_bytes - after_bytes)
        return {
            "ok": True,
            "before_bytes": int(before_bytes),
            "after_bytes": int(after_bytes),
            "saved_bytes": int(saved),
            "before_fmt": format_size(before_bytes),
            "after_fmt": format_size(after_bytes),
            "saved_fmt": format_size(saved),
            "compacted_files": compacted,
        }

    # -- scan history -------------------------------------------------------
    def record_scan_history(
        self,
        volume_serial: str,
        display_name: str = "",
        label: str = "",
        drive_type: str = "",
        used_bytes: int = 0,
        file_count: int = 0,
        folder_count: int = 0,
        duration_sec: float = 0.0,
        files_per_sec: float = 0.0,
        mb_per_sec: float = 0.0,
        timed_out: bool = False,
    ) -> None:
        """Persist one scan run and keep only the latest 200 entries overall."""
        now_iso = datetime.now().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scan_history (
                    volume_serial, display_name, label, drive_type, used_bytes,
                    file_count, folder_count, duration_sec, files_per_sec,
                    mb_per_sec, timed_out, scanned_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    volume_serial,
                    display_name,
                    label,
                    drive_type,
                    int(used_bytes or 0),
                    int(file_count or 0),
                    int(folder_count or 0),
                    float(duration_sec or 0.0),
                    float(files_per_sec or 0.0),
                    float(mb_per_sec or 0.0),
                    1 if timed_out else 0,
                    now_iso,
                ),
            )
            # Retain only the latest 200 entries overall.
            conn.execute(
                """
                DELETE FROM scan_history WHERE id NOT IN (
                    SELECT id FROM scan_history ORDER BY id DESC LIMIT 200
                )
                """
            )
        # Keep drives.last_scan_duration_sec inside the drive's shard DB in sync.
        shard_path = self._find_shard_path(volume_serial)
        if shard_path:
            try:
                with self._lock, open_sqlite_connection(shard_path) as sconn:
                    sconn.execute(
                        "UPDATE drives SET last_scan_duration_sec = ? WHERE volume_serial = ?",
                        (float(duration_sec or 0.0), (volume_serial or "").strip().upper()),
                    )
            except sqlite3.DatabaseError:
                pass

    def append_scan_error(self, volume_serial: str, message: str) -> None:
        """Append a warning to a drive's persisted scan_errors (kept trimmed to 50)."""
        serial = (volume_serial or "").strip().upper()
        if not serial or not message:
            return
        shard_path = self._find_shard_path(serial)
        if not shard_path:
            return
        with self._lock, open_sqlite_connection(shard_path) as conn:
            row = conn.execute("SELECT scan_errors FROM drives WHERE volume_serial = ?", (serial,)).fetchone()
            if row is None:
                return
            try:
                errors = json.loads(row["scan_errors"] or "[]")
            except Exception:
                errors = []
            errors.append(message)
            conn.execute(
                "UPDATE drives SET scan_errors = ? WHERE volume_serial = ?",
                (json.dumps(errors[-50:], ensure_ascii=False), serial),
            )

    def get_scan_history(self, limit: int = 30) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM scan_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _fmt_duration(seconds: float) -> str:
        total = int(round(float(seconds or 0.0)))
        hrs, rem = divmod(total, 3600)
        mins, secs = divmod(rem, 60)
        if hrs > 0:
            return f"{hrs:02d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"

    def estimate_scan_duration(
        self,
        volume_serial: str,
        used_bytes: int,
        drive_type: str = "removable",
        cached_file_count: int = 0,
    ) -> Dict[str, Any]:
        """Three-tier self-learning scan duration estimator.

        Returns:
            estimated_sec, estimated_fmt, source, confidence,
            previous_duration_sec, previous_duration_fmt
        """
        volume_serial = (volume_serial or "").strip().upper()
        used_bytes = int(used_bytes or 0)
        drive_type = str(drive_type or "removable").lower()
        cached_file_count = int(cached_file_count or 0)

        history = self.get_scan_history(limit=200)

        def est_files_for(hist_used: int, hist_files: int) -> int:
            if cached_file_count > 0:
                return cached_file_count
            if hist_used > 0 and hist_files > 0:
                return max(1, int(hist_files * (used_bytes / max(1, hist_used))))
            return max(1, cached_file_count or 1)

        # ------------------------------------------------------------------
        # Tier 1 — exact drive history (high confidence)
        # ------------------------------------------------------------------
        own_runs = [
            r for r in history
            if str(r.get("volume_serial") or "").upper() == volume_serial
            and float(r.get("duration_sec") or 0) > 0.5
            and int(r.get("timed_out") or 0) == 0
        ]
        if own_runs:
            runs = sorted(own_runs, key=lambda r: int(r.get("id") or 0))
            weights = list(range(1, len(runs) + 1))
            total_w = float(sum(weights))
            prev_dur = float(runs[-1].get("duration_sec") or 0)
            weighted_dur = sum(
                float(r.get("duration_sec") or 0) * w for r, w in zip(runs, weights)
            ) / total_w
            hist_used = float(runs[-1].get("used_bytes") or 0)
            hist_files = int(runs[-1].get("file_count") or 0)
            est_files = est_files_for(int(hist_used), hist_files)
            scale = 0.5 * (used_bytes / max(1, int(hist_used))) + 0.5 * (
                est_files / max(1, hist_files)
            )
            estimated_sec = max(2.0, weighted_dur * scale)
            return {
                "estimated_sec": round(estimated_sec, 1),
                "estimated_fmt": self._fmt_duration(estimated_sec),
                "source": "drive_history",
                "confidence": "high",
                "previous_duration_sec": round(prev_dur, 1),
                "previous_duration_fmt": self._fmt_duration(prev_dur),
            }

        # ------------------------------------------------------------------
        # Tier 2 — fleet / drive-type calibration (medium confidence)
        # ------------------------------------------------------------------
        fleet_runs = [
            r for r in history
            if float(r.get("duration_sec") or 0) > 0.5
            and int(r.get("timed_out") or 0) == 0
        ]
        if drive_type != "removable":
            typed = [
                r for r in fleet_runs if str(r.get("drive_type") or "").lower() == drive_type
            ]
            if typed:
                fleet_runs = typed
        if fleet_runs:
            bytes_per_file_list = []
            files_per_sec_list = []
            mb_per_sec_list = []
            for r in fleet_runs:
                dur = float(r.get("duration_sec") or 0)
                ub = int(r.get("used_bytes") or 0)
                fc = int(r.get("file_count") or 0)
                if dur <= 0:
                    continue
                if fc > 0 and ub > 0:
                    bytes_per_file_list.append(ub / fc)
                files_per_sec_list.append(fc / dur)
                mb_per_sec_list.append((ub / 1e6) / dur)
            if files_per_sec_list and mb_per_sec_list:
                import statistics

                med_fps = statistics.median(files_per_sec_list)
                med_mbps = statistics.median(mb_per_sec_list)
                med_bpf = (
                    statistics.median(bytes_per_file_list) if bytes_per_file_list else 0.0
                )
                est_files = (
                    cached_file_count
                    if cached_file_count > 0
                    else (max(1, int(used_bytes / med_bpf)) if med_bpf > 0 else 1)
                )
                file_sec = (est_files / med_fps) * 0.70 if med_fps > 0 else 0.0
                mb_sec = ((used_bytes / 1e6) / med_mbps) * 0.30 if med_mbps > 0 else 0.0
                estimated_sec = max(2.0, file_sec + mb_sec)
                prev = fleet_runs[0]  # most recent overall
                prev_dur = float(prev.get("duration_sec") or 0)
                return {
                    "estimated_sec": round(estimated_sec, 1),
                    "estimated_fmt": self._fmt_duration(estimated_sec),
                    "source": "fleet_history",
                    "confidence": "medium",
                    "previous_duration_sec": round(prev_dur, 1),
                    "previous_duration_fmt": self._fmt_duration(prev_dur),
                }

        # ------------------------------------------------------------------
        # Tier 3 — cold-start hardware baseline (low confidence)
        # ------------------------------------------------------------------
        if drive_type == "fixed":
            files_per_sec, mb_per_sec = 350.0, 600.0
        else:
            files_per_sec, mb_per_sec = 45.0, 180.0
        est_files = cached_file_count if cached_file_count > 0 else max(
            1, int(used_bytes / 2_000_000)
        )
        file_sec = est_files / files_per_sec
        mb_sec = (used_bytes / 1e6) / mb_per_sec
        estimated_sec = max(2.0, file_sec + mb_sec)
        return {
            "estimated_sec": round(estimated_sec, 1),
            "estimated_fmt": self._fmt_duration(estimated_sec),
            "source": "hardware_baseline",
            "confidence": "low",
            "previous_duration_sec": 0.0,
            "previous_duration_fmt": "—",
        }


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
    verification_method: str = ""
    quick_hash: str = ""
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.verification_method:
            self.verification_method = self.verification or "full_sha256"
        else:
            self.verification = self.verification_method
        if not self.quick_hash and self.master is not None:
            self.quick_hash = self.master.quick_hash or ""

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
            "quick_hash": self.quick_hash,
            "quick_hash_short": self.quick_hash[:12],
            "size": int(self.size),
            "size_fmt": format_size(self.size),
            "verified": bool(self.verified),
            "verification": self.verification,
            "verification_method": self.verification_method,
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
    full_path: str = ""

    def to_dict(self) -> Dict:
        return {
            "volume_serial": self.volume_serial,
            "drive_label": self.drive_label,
            "rel_path": self.rel_path,
            "full_path": self.full_path,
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
    is_paused: bool = False
    verified_candidates: int = 0
    total_candidates: int = 0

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
    def __init__(self, app_dir: str, db_path: Optional[str] = None, catalogs_dir: Optional[str] = None):
        self.app_dir = app_dir
        self.db_path = db_path or os.path.join(app_dir, "driveradar_fleet.db")
        self.catalogs_dir = catalogs_dir or os.path.join(app_dir, "catalogs")
        self.catalog = CatalogDB(self.db_path, catalogs_dir=self.catalogs_dir)

    # -- indexing ---------------------------------------------------------
    def index_drive(
        self,
        root_path: str,
        calendar: str = "shamsi",
        drive_info: Optional[drive_identity.DriveInfo] = None,
        compute_full: bool = False,
        min_size_bytes: int = 0,
        cancel_event: Optional[threading.Event] = None,
        pause_event: Optional[threading.Event] = None,
        resume: bool = False,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
        scan_timeout_sec: Optional[float] = None,
        sha_stage_max_sec: Optional[float] = None,
        stall_timeout_sec: Optional[float] = None,
    ) -> Dict:
        """Checkpointed, resumable single-pass drive indexing.

        Every 250 files (or every 10 seconds, whichever comes first) the indexed
        batch is upserted into SQLite inside a single transaction, so interrupting a
        multi-terabyte scan never loses progress. With ``resume=True`` already
        checkpointed files whose size/mtime still match are reused from SQLite
        without re-reading from disk. A ``pause_event`` flushes the current buffer,
        persists ``scan_state='paused'`` with a checkpoint JSON and returns a
        partial result the caller can resume later.
        """
        t0 = time.time()
        abs_root = os.path.abspath(root_path)
        if not os.path.exists(win_long_path(abs_root)):
            raise FileNotFoundError(abs_root)

        info = drive_info or drive_identity.get_volume_info(abs_root)
        serial = info.volume_serial.upper()

        timeouts = compute_adaptive_timeouts(info, used_bytes=info.used_bytes)
        effective_scan_timeout = (
            float(scan_timeout_sec) if scan_timeout_sec is not None else float(timeouts["scan_timeout_sec"])
        )
        effective_stall = float(stall_timeout_sec) if stall_timeout_sec is not None else float(timeouts["stall_timeout_sec"])
        sha_stage_max = float(sha_stage_max_sec) if sha_stage_max_sec is not None else float(timeouts["sha_stage_max_sec"])
        scan_deadline = t0 + effective_scan_timeout

        # Carry forward cached full SHA-256 for unchanged files on re-scan.
        old_hashes: Dict[str, Tuple[int, str, str]] = {}
        # Resume cache: rel_path -> (size, mtime, quick_hash, full_sha256).
        cached_by_rel: Dict[str, Tuple[int, float, str, str]] = {}
        if resume:
            for old in self.catalog.get_files(serial):
                cached_by_rel[old.rel_path] = (old.size, old.mtime, old.quick_hash, old.full_sha256)
                if old.full_sha256:
                    old_hashes[old.rel_path] = (old.size, old.quick_hash, old.full_sha256)
        else:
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
            skip_win_sxs=True,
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
        on_disk_rel = {sf.rel_path for sf in scan.files}

        files: List[IndexedFile] = []
        quick_count = 0
        full_count = 0
        done = 0
        timed_out = False
        buffer: List[IndexedFile] = []
        last_flush = t0

        now_iso = datetime.now().isoformat()
        drive_partial: Dict[str, Any] = {
            "volume_serial": serial,
            "label": info.label or "",
            "mount_point": info.mount_point or "",
            "root_path": abs_root,
            "total_bytes": int(info.total_bytes),
            "free_bytes": int(info.free_bytes),
            "filesystem": info.filesystem or "",
            "drive_type": info.drive_type or "",
            "file_count": len(cached_by_rel),
            "total_indexed_bytes": sum(c[0] for c in cached_by_rel.values()),
            "quick_hashed_count": sum(1 for c in cached_by_rel.values() if c[2]),
            "full_sha_count": sum(1 for c in cached_by_rel.values() if c[3]),
            "last_scan_at": now_iso,
            "last_scan_duration_sec": 0.0,
            "scan_state": "in_progress",
            "checkpoint_json": {"done": 0, "total": total_files, "percent": 0.0},
        }

        def flush_buffer() -> None:
            nonlocal buffer
            if not buffer:
                return
            pct = 100.0 * (done / max(1, total_files)) if total_files else 100.0
            drive_partial["scan_state"] = "in_progress"
            drive_partial["checkpoint_json"] = {
                "done": done,
                "total": total_files,
                "percent": round(pct, 1),
            }
            self.catalog.upsert_files_checkpoint(drive_partial, list(buffer))
            buffer = []

        def persist_paused() -> Dict:
            flush_buffer()
            pct = 100.0 * (done / max(1, total_files)) if total_files else 100.0
            drive_partial["scan_state"] = "paused"
            drive_partial["checkpoint_json"] = {
                "done": done,
                "total": total_files,
                "percent": round(pct, 1),
                "paused_at": datetime.now().isoformat(),
            }
            self.catalog.upsert_files_checkpoint(drive_partial, [])
            return {
                "paused": True,
                "cancelled": False,
                "volume_serial": serial,
                "completed_files": done,
                "total_files": total_files,
                "percent": round(pct, 1),
                "scan_state": "paused",
                "errors": errors[:100],
                "elapsed_sec": time.time() - t0,
            }

        # Persist preliminary drive metadata + folder tree immediately after
        # directory discovery, so a pause/reboot before any file is hashed is still
        # resumable — and save the .txt tree map file to maps/ right away!
        tree_map = mapper.render_tree(scan.root, calendar=calendar)
        folders = mapper.collect_folder_records(scan.root)
        drive_partial["tree_map"] = tree_map
        self.catalog.upsert_files_checkpoint(drive_partial, [], tree_map=tree_map, folders=folders)
        if tree_map:
            try:
                self.save_drive_map_file(serial, calendar=calendar)
            except Exception:
                pass

        def persist_cancelled() -> Dict:
            flush_buffer()
            pct = 100.0 * (done / max(1, total_files)) if total_files else 0.0
            drive_partial["scan_state"] = "incomplete"
            drive_partial["checkpoint_json"] = {
                "done": done,
                "total": total_files,
                "percent": round(pct, 1),
                "cancelled_at": datetime.now().isoformat(),
            }
            self.catalog.upsert_files_checkpoint(drive_partial, [])
            return {
                "cancelled": True,
                "volume_serial": serial,
                "errors": errors,
                "elapsed_sec": time.time() - t0,
            }

        for sf in scan.files:
            if pause_event is not None and pause_event.is_set():
                return persist_paused()
            if cancel_event is not None and cancel_event.is_set():
                return persist_cancelled()
            if time.time() > scan_deadline and not timed_out:
                # Graceful adaptive timeout recovery: everything indexed so far is
                # already checkpointed; keep the drive resumable (not 'complete').
                timed_out = True
                errors.append(
                    f"Adaptive indexing timeout reached ({timeouts['scan_timeout_fmt']}): partial index committed, "
                    "remaining files left unverified and safe to rescan later."
                )
                break

            done += 1
            if progress_cb and (done == 1 or done % 25 == 0 or done == total_files):
                pct = round(100.0 * (done / max(1, total_files)), 1) if total_files else 100.0
                progress_cb("Indexing files (3-point quick hash)", pct, sf.name)

            cached = cached_by_rel.get(sf.rel_path)
            reuse_quick = (
                cached is not None
                and cached[0] == sf.size
                and abs(cached[1] - sf.mtime) < 1.5
                and bool(cached[2])
            )
            if reuse_quick:
                # Reuse the checkpointed quick hash (+ full SHA-256) without
                # re-reading the file from disk.
                qh = cached[2]
                fh = cached[3]
                quick_count += 1
                if fh:
                    full_count += 1
            else:
                qh = ""
                try:
                    qh = compute_quick_hash(sf.path, stall_timeout_sec=effective_stall, drive_type=info.drive_type)
                    quick_count += 1
                except FileStallTimeoutError as exc:
                    errors.append(f"Stall timeout on {exc.filepath}: file skipped, kept unverified.")
                    qh = ""
                except Exception as exc:
                    errors.append(f"Quick hash error for {sf.path}: {exc}")

                fh = ""
                old_cached = old_hashes.get(sf.rel_path)
                if old_cached and old_cached[0] == sf.size and old_cached[1] == qh and old_cached[2]:
                    fh = old_cached[2]
                elif compute_full and qh:
                    try:
                        got = compute_full_sha256(
                            sf.path,
                            cancel_event=cancel_event,
                            stall_timeout_sec=effective_stall,
                            drive_type=info.drive_type,
                        )
                        if got is None:
                            return persist_cancelled()
                        fh = got
                    except FileStallTimeoutError as exc:
                        errors.append(f"Stall timeout on {exc.filepath}: file skipped, kept unverified.")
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
            buffer.append(files[-1])

            if len(buffer) >= 250 or time.time() - last_flush >= 10.0:
                flush_buffer()
                last_flush = time.time()

        flush_buffer()

        if timed_out:
            pct = 100.0 * (done / max(1, total_files)) if total_files else 0.0
            drive_partial["scan_state"] = "incomplete"
            drive_partial["checkpoint_json"] = {
                "done": done,
                "total": total_files,
                "percent": round(pct, 1),
                "timed_out_at": datetime.now().isoformat(),
            }
            self.catalog.upsert_files_checkpoint(drive_partial, [], tree_map=tree_map)
            return {
                "cancelled": False,
                "timed_out": True,
                "timeout_reached": True,
                "paused": False,
                "volume_serial": serial,
                "label": info.label or "",
                "file_count": len(files),
                "total_bytes": sum(f.size for f in files),
                "total_size_fmt": format_size(sum(f.size for f in files)),
                "quick_hashed_count": quick_count,
                "full_sha_count": full_count,
                "folder_count": len(folders),
                "tree_map": tree_map,
                "errors": errors[:50],
                "elapsed_sec": time.time() - t0,
                "scan_timeout_sec": effective_scan_timeout,
                "sha_stage_max_sec": sha_stage_max,
            }

        # Drive finished cleanly: prune deleted files no longer on disk without
        # hitting SQLite's SQLITE_MAX_VARIABLE_NUMBER limit on large drives (>32,766 files).
        with self.catalog._connect_shard(serial, label=info.label or "", create=True) as conn:
            existing_rels = {
                r[0]
                for r in conn.execute(
                    "SELECT rel_path FROM files WHERE volume_serial = ?", (serial,)
                ).fetchall()
            }
            stale_rels = list(existing_rels - on_disk_rel)
            if stale_rels:
                conn.executemany(
                    "DELETE FROM files WHERE volume_serial = ? AND rel_path = ?",
                    [(serial, r) for r in stale_rels],
                )

        now_iso = datetime.now().isoformat()
        elapsed = time.time() - t0
        total_indexed_bytes = sum(int(sf.size) for sf in scan.files)
        drive_partial.update(
            {
                "file_count": total_files,
                "total_indexed_bytes": total_indexed_bytes,
                "quick_hashed_count": quick_count,
                "full_sha_count": full_count,
                "last_scan_at": now_iso,
                "last_scan_duration_sec": elapsed,
                "tree_map": tree_map,
                "scan_errors": errors[:100],
                "scan_state": "complete",
                "checkpoint_json": {
                    "done": total_files,
                    "total": total_files,
                    "percent": 100.0,
                    "completed_at": now_iso,
                },
            }
        )
        self.catalog.upsert_files_checkpoint(
            drive_partial, [], tree_map=tree_map, folders=folders
        )
        if tree_map:
            try:
                self.save_drive_map_file(serial, calendar=calendar)
            except Exception:
                pass
        if progress_cb:
            progress_cb("Scan complete", 100.0, info.label or serial)

        return {
            "cancelled": False,
            "timed_out": False,
            "timeout_reached": False,
            "paused": False,
            "volume_serial": serial,
            "label": info.label or "",
            "file_count": total_files,
            "total_bytes": total_indexed_bytes,
            "total_size_fmt": format_size(total_indexed_bytes),
            "quick_hashed_count": quick_count,
            "full_sha_count": full_count,
            "folder_count": len(folders),
            "tree_map": tree_map,
            "errors": errors[:50],
            "elapsed_sec": elapsed,
            "scan_timeout_sec": effective_scan_timeout,
            "sha_stage_max_sec": sha_stage_max,
        }

    # -- auto-radar analysis ---------------------------------------------
    def analyze_fleet(
        self,
        online_drives: Optional[List[drive_identity.DriveInfo]] = None,
        large_folder_threshold: int = DEFAULT_LARGE_FOLDER_BYTES,
        cancel_event: Optional[threading.Event] = None,
        pause_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
        target_serials: Optional[Set[str]] = None,
        ignore_skip_flag: bool = False,
        verify_sha: bool = True,
        verification_mode: str = DEFAULT_VERIFICATION_MODE,
        smart_sha_max_bytes: int = DEFAULT_SMART_SHA_MAX_BYTES,
    ) -> RadarFindings:
        mode = str(verification_mode or DEFAULT_VERIFICATION_MODE).strip()
        if mode not in VALID_VERIFICATION_MODES:
            raise ValueError(f"Unsupported verification_mode: {verification_mode}")
        sha_threshold = max(0, int(smart_sha_max_bytes if smart_sha_max_bytes is not None else DEFAULT_SMART_SHA_MAX_BYTES))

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

        # Step 1: quick-hash candidate groups.
        quick_groups: Dict[Tuple[int, str], List[IndexedFile]] = defaultdict(list)
        for f in files:
            if f.quick_hash and f.size > 0:
                quick_groups[(f.size, f.quick_hash)].append(f)

        candidate_groups = [g for g in quick_groups.values() if len(g) > 1]
        unverified: List[UnverifiedCluster] = []
        quick_promoted_groups: List[Tuple[str, List[IndexedFile]]] = []
        quick_promoted_file_ids: Set[int] = set()
        sha_candidate_groups: List[List[IndexedFile]] = []

        target_serials_up = {str(s).upper() for s in target_serials} if target_serials else None

        def group_matches_target(group: List[IndexedFile]) -> bool:
            if target_serials_up is None:
                return True
            return any(str(f.volume_serial).upper() in target_serials_up for f in group)

        def quick_tier_for(group: List[IndexedFile]) -> Optional[str]:
            """Return 'quick_hash' / 'quick_hash_large' if group qualifies without full SHA-256."""
            if mode == "quick_hash":
                return "quick_hash"
            if mode == "smart_hybrid" and int(group[0].size or 0) >= sha_threshold:
                return "quick_hash_large"
            return None

        def has_conflicting_known_sha(group: List[IndexedFile]) -> bool:
            known = {f.full_sha256 for f in group if f.full_sha256}
            return len(known) > 1

        if not verify_sha:
            # Fast cached-only mode (used on startup): skip all disk reads and
            # SHA-256 hashing so findings restore instantaneously from SQLite.
            for group in candidate_groups:
                if all(f.full_sha256 for f in group):
                    continue
                tier = quick_tier_for(group)
                if tier is not None and not has_conflicting_known_sha(group):
                    quick_promoted_groups.append((tier, list(group)))
                    for gf in group:
                        quick_promoted_file_ids.add(id(gf))
                else:
                    unverified.append(
                        UnverifiedCluster(
                            size=group[0].size,
                            quick_hash=group[0].quick_hash,
                            files=list(group),
                            reason="full_sha256_verification_required",
                        )
                    )
            findings.unverified_clusters = unverified
        else:
            # Partition candidate groups according to verification_mode and threshold.
            # Explicit per-drive "Verify SHA-256 Only" (ignore_skip_flag=True) always
            # forces full SHA-256 for that target drive's candidates.
            for group in candidate_groups:
                if all(f.full_sha256 for f in group):
                    continue
                force_full = ignore_skip_flag and group_matches_target(group)
                if not force_full:
                    tier = quick_tier_for(group)
                    if tier is not None and not has_conflicting_known_sha(group):
                        quick_promoted_groups.append((tier, list(group)))
                        for gf in group:
                            quick_promoted_file_ids.add(id(gf))
                        continue
                sha_candidate_groups.append(group)

            if sha_candidate_groups:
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

                # Step 2: full SHA-256 verification ONLY for groups requiring full SHA-256.
                # Byte-weighted progress: percentage = total candidate bytes hashed, so the
                # UI never freezes at 20% on multi-gigabyte files.
                skip_serials: Set[str] = set()
                if not ignore_skip_flag:
                    for d in drives:
                        if int(d.get("skip_auto_sha") or 0) == 1:
                            skip_serials.add(str(d["volume_serial"]).upper())

                # Split ALL in-scope candidate files (including groups that are
                # already fully verified from a previous/paused run) into
                # already_verified (non-empty f.full_sha256 in SQLite) and
                # pending_verify (empty f.full_sha256). Already-verified files
                # are NEVER re-read, and pre-counting them makes the progress bar
                # resume at the exact previous percentage instead of 0%.
                scoped_files: List[IndexedFile] = []
                for group in candidate_groups:
                    if any(id(gf) in quick_promoted_file_ids for gf in group):
                        continue
                    if target_serials_up is not None and not group_matches_target(group):
                        continue
                    force_full_scope = ignore_skip_flag and group_matches_target(group)
                    if not force_full_scope:
                        tier = quick_tier_for(group)
                        if tier is not None and not has_conflicting_known_sha(group):
                            continue
                    for f in group:
                        if str(f.volume_serial).upper() in skip_serials:
                            continue
                        scoped_files.append(f)
                already_verified = [f for f in scoped_files if f.full_sha256]
                hash_needed = [f for f in scoped_files if not f.full_sha256 and resolve_path(f)]
                total_candidate_bytes = sum(int(f.size or 0) for f in already_verified) + sum(
                    int(f.size or 0) for f in hash_needed
                )
                total_candidates = len(already_verified) + len(hash_needed)

                # Adaptive SHA stage budget proportional ONLY to candidate bytes requiring full SHA-256.
                agg_used = 0
                any_fixed = False
                for d in drives:
                    tb = int(d.get("total_bytes") or 0)
                    fb = int(d.get("free_bytes") or 0)
                    agg_used += max(0, tb - fb)
                    if str(d.get("drive_type") or "").lower() == "fixed":
                        any_fixed = True
                stage_timeouts = compute_adaptive_timeouts(
                    {"drive_type": "fixed" if any_fixed else "removable", "total_bytes": 0, "used_bytes": agg_used},
                    used_bytes=agg_used,
                    candidate_sha_bytes=total_candidate_bytes,
                    verification_mode="strict_sha256" if ignore_skip_flag else mode,
                    smart_sha_max_bytes=sha_threshold,
                )
                sha_stage_max_sec = float(stage_timeouts["sha_stage_max_sec"])
                stage_t0 = time.time()
                sha_deadline = stage_t0 + sha_stage_max_sec
                hashed_bytes = 0
                timed_out = False
                timeout_serials: Set[str] = set()

                def drive_type_for(volume_serial: str) -> str:
                    conn = online_map.get((volume_serial or "").upper())
                    if conn is not None:
                        return conn.drive_type or "removable"
                    cat = drives_by_serial.get((volume_serial or "").upper()) or {}
                    return str(cat.get("drive_type") or "removable")

                last_sha_progress = [0.0]
                current_sha_name = [""]

                def progress_bytes(n: int) -> None:
                    nonlocal hashed_bytes
                    hashed_bytes += n
                    if progress_cb and total_candidate_bytes > 0:
                        now_t = time.time()
                        if now_t - last_sha_progress[0] >= 0.25:
                            last_sha_progress[0] = now_t
                            pct = 20.0 + 60.0 * (hashed_bytes / max(1, total_candidate_bytes))
                            detail = f"{done:,} / {total_candidates:,} · {current_sha_name[0]}"
                            progress_cb("Verifying full SHA-256", min(80.0, pct), detail)

                def opt_out_cancelled(current_serial: Optional[str] = None) -> None:
                    mark_serials = set(target_serials_up or [])
                    if current_serial:
                        mark_serials.add(str(current_serial).upper())
                    for g in sha_candidate_groups:
                        for gf in g:
                            if not gf.full_sha256:
                                mark_serials.add(str(gf.volume_serial).upper())
                    for s in mark_serials:
                        try:
                            self.catalog.set_drive_skip_auto_sha(s, True)
                        except Exception:
                            pass

                done = len(already_verified)
                paused = False
                # Pre-count persisted hashes so the bar resumes at the previous
                # percentage instead of restarting at 0%.
                hashed_bytes = sum(int(f.size or 0) for f in already_verified)
                # Buffered, shard-aware persistence: hashes are flushed in batches
                # of SHA_PERSIST_FLUSH_EVERY, and immediately on pause/cancel/end.
                batch_sha: Dict[str, List[Tuple[int, str, str]]] = defaultdict(list)
                newly_hashed = 0

                def _flush_sha_batch(pending=batch_sha) -> None:
                    for batch_serial, rows in list(pending.items()):
                        for row_id, row_sha, row_rel in rows:
                            try:
                                self.catalog.update_full_sha256(batch_serial, row_id, row_sha, row_rel)
                            except Exception:
                                continue
                        rows.clear()
                    pending.clear()

                # Pre-count every persisted hash so the bar resumes at the
                # previous percentage (e.g. 64.2%) instead of restarting at 0%.
                if progress_cb and total_candidates > 0:
                    initial_pct = 20.0 + 60.0 * (hashed_bytes / max(1, total_candidate_bytes))
                    progress_cb(
                        "Verifying full SHA-256",
                        min(80.0, initial_pct),
                        f"{done:,} / {total_candidates:,} · Resuming…",
                    )
                for group in sha_candidate_groups:
                    if paused:
                        break
                    group_unverified: List[IndexedFile] = []
                    group_timeout = False
                    if target_serials_up is not None and not group_matches_target(group):
                        unverified.append(
                            UnverifiedCluster(
                                size=group[0].size,
                                quick_hash=group[0].quick_hash,
                                files=list(group),
                                reason="out_of_scope_target",
                            )
                        )
                        continue
                    for f in group:
                        if pause_event is not None and pause_event.is_set():
                            paused = True
                            _flush_sha_batch()
                            break
                        if cancel_event is not None and cancel_event.is_set():
                            _flush_sha_batch()
                            opt_out_cancelled(str(f.volume_serial))
                            return findings
                        if timed_out or time.time() > sha_deadline:
                            timed_out = True
                            group_timeout = True
                            break
                        if f.full_sha256:
                            continue
                        if not ignore_skip_flag and str(f.volume_serial).upper() in skip_serials:
                            group_unverified.append(f)
                            continue
                        done += 1
                        path = resolve_path(f)
                        if not path:
                            group_unverified.append(f)
                            continue
                        current_sha_name[0] = f.name
                        if progress_cb and (done == 1 or time.time() - last_sha_progress[0] >= 0.25):
                            last_sha_progress[0] = time.time()
                            pct = 20.0 + 60.0 * (hashed_bytes / max(1, total_candidate_bytes))
                            progress_cb("Verifying full SHA-256", min(80.0, pct), f"{done:,} / {total_candidates:,} · {f.name}")
                        try:
                            sha = compute_full_sha256(
                                path,
                                cancel_event=cancel_event,
                                stall_timeout_sec=None,
                                drive_type=drive_type_for(f.volume_serial),
                                progress_bytes_cb=progress_bytes,
                            )
                            if sha is None:
                                _flush_sha_batch()
                                opt_out_cancelled(str(f.volume_serial))
                                return findings
                            f.full_sha256 = sha
                            # Persist inside the EXACT drive shard (volume_serial),
                            # never by file_id alone: ids restart at 1 per shard.
                            # Buffered so hashes are flushed every 25 files AND
                            # immediately on pause/cancel/completion.
                            batch_sha[f.volume_serial.upper()].append((int(f.file_id or 0), sha, f.rel_path))
                            newly_hashed += 1
                            if newly_hashed % SHA_PERSIST_FLUSH_EVERY == 0:
                                _flush_sha_batch()
                        except FileStallTimeoutError as exc:
                            findings.errors.append(f"Stall timeout on {exc.filepath}: file skipped, kept unverified.")
                            timeout_serials.add(f.volume_serial.upper())
                            group_unverified.append(f)
                            continue
                        except Exception as exc:
                            findings.errors.append(f"SHA-256 verification failed for {f.full_path}: {exc}")
                            group_unverified.append(f)
                            continue
                        if progress_cb and (done == 1 or done % 8 == 0 or done == total_candidates):
                            last_sha_progress[0] = time.time()
                            pct = 20.0 + 60.0 * (hashed_bytes / max(1, total_candidate_bytes))
                            detail = f"{done:,} / {total_candidates:,} · {f.name}"
                            progress_cb("Verifying full SHA-256", min(80.0, pct), detail)

                    if timed_out and group_timeout:
                        for f in group:
                            timeout_serials.add(f.volume_serial.upper())

                    if timed_out:
                        _flush_sha_batch()

                    if group_unverified:
                        unverified.append(
                            UnverifiedCluster(
                                size=group[0].size,
                                quick_hash=group[0].quick_hash,
                                files=list(group),
                                reason="adaptive_timeout_reached" if group_timeout else "full_sha256_verification_required",
                            )
                        )

                # Final flush: pause / cancel / timeout / completion must never
                # lose an already-computed hash.
                _flush_sha_batch()

                if paused:
                    findings.is_paused = True
                    findings.verified_candidates = done
                    findings.total_candidates = total_candidates
                    if progress_cb and total_candidates > 0:
                        paused_pct = 20.0 + 60.0 * (hashed_bytes / max(1, total_candidate_bytes))
                        progress_cb(
                            "Verifying full SHA-256",
                            min(80.0, paused_pct),
                            f"{done:,} / {total_candidates:,} · Paused",
                        )

                if timed_out:
                    findings._timed_out = True
                    findings.errors.append(
                        "Adaptive SHA-256 stage timeout reached: remaining duplicate groups left unverified "
                        "(kept in unverified clusters, never quarantined). Rescan to complete verification."
                    )
                    for serial in sorted(timeout_serials):
                        try:
                            self.catalog.append_scan_error(
                                serial,
                                f"Adaptive SHA-256 stage timeout ({stage_timeouts['sha_stage_max_fmt']}): remaining "
                                "duplicate groups left unverified, never quarantined.",
                            )
                        except Exception:
                            pass

            findings.unverified_clusters = unverified

        # Step 3: exact duplicate clusters (full SHA-256 + quick-hash-verified tiers).
        sha_groups: Dict[str, List[IndexedFile]] = defaultdict(list)
        for f in files:
            if id(f) in quick_promoted_file_ids:
                continue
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
                reason = self._explain_choice(master, dup, verification_method="full_sha256")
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
                    quick_hash=master.quick_hash or "",
                    size=master.size,
                    master=master,
                    duplicates=candidates,
                    verified=True,
                    verification="full_sha256",
                    verification_method="full_sha256",
                    reason="Verified byte-identical SHA-256 match",
                )
            )

        for tier, group in quick_promoted_groups:
            if len(group) < 2:
                continue
            ranked = rank_files_for_master(group)
            master = ranked[0]
            candidates = []
            for dup in ranked[1:]:
                ext_protected = dup.ext in DEFAULT_PROTECTED_EXTS
                is_coll = dup.is_collect
                reason = self._explain_choice(master, dup, verification_method=tier)
                candidates.append(
                    DuplicateCandidate(
                        file=dup,
                        is_protected=ext_protected,
                        can_quarantine=not ext_protected,
                        is_collect=is_coll,
                        reason=reason,
                    )
                )
            cluster_reason = (
                "Verified exact byte size + 3-point 192KB quick hash (large file threshold)"
                if tier == "quick_hash_large"
                else "Verified exact byte size + 3-point 192KB quick hash"
            )
            clusters.append(
                DuplicateCluster(
                    cluster_id=0,
                    sha256="",
                    quick_hash=master.quick_hash or "",
                    size=master.size,
                    master=master,
                    duplicates=candidates,
                    verified=True,
                    verification=tier,
                    verification_method=tier,
                    reason=cluster_reason,
                )
            )

        clusters.sort(key=lambda c: (-c.size, c.sha256 or "", c.quick_hash or ""))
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

        if progress_cb and not findings.is_paused:
            progress_cb("Radar analysis complete", 100.0, "")
        return findings

    def _explain_choice(
        self,
        master: IndexedFile,
        dup: IndexedFile,
        verification_method: str = "full_sha256",
    ) -> str:
        m_low = _lower_rel(master.rel_path)
        d_low = _lower_rel(dup.rel_path)
        for kw in CLEANUP_KEYWORDS:
            if _path_has_keyword(d_low, kw) and not _path_has_keyword(m_low, kw):
                return f"cleanup folder marker: {kw}"
        for kw in MASTER_KEYWORDS:
            if _path_has_keyword(m_low, kw) and not _path_has_keyword(d_low, kw):
                return f"master folder marker: {kw}"
        if verification_method in ("quick_hash_large", "quick_hash"):
            return "exact byte size + 3-point quick hash match; shallower/original path kept as master"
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
                base_root = d.get("root_path") or d.get("mount_point") or ""
                full_p = os.path.join(base_root, *[p for p in rel.split("/") if p]) if base_root else ""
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
                        full_path=full_p,
                    )
                )
        results.sort(key=lambda r: (-r.size, r.rel_path.lower()))
        return results

    def render_drive_map(self, volume_serial: str, calendar: str = "shamsi") -> str:
        return self.catalog.get_tree_map(volume_serial, calendar=calendar)

    def save_drive_map_file(
        self,
        volume_serial: str,
        calendar: Optional[str] = None,
        display_name: str = "",
    ) -> str:
        """Render a drive's ASCII tree map and persist it atomically as utf-8-sig .txt."""
        serial = (volume_serial or "").strip().upper()
        if not serial:
            raise ValueError("volume_serial is required")
        cal = calendar or self.catalog.get_setting("calendar", "shamsi") or "shamsi"
        tree_text = self.render_drive_map(serial, calendar=cal) or ""
        drive = self.catalog.get_drive(serial) or {}
        custom = (display_name or "").strip()
        raw_label = (
            (custom if custom and custom.upper() != serial else "")
            or (drive.get("label") or "").strip()
            or (drive.get("root_path") or "").strip()
            or serial
        )
        safe_label = "".join(ch for ch in raw_label if ch.isalnum() or ch in (" ", "-", "_")).strip() or "Drive"
        safe_label = safe_label.replace(" ", "_")
        serial_short = f"{serial[:4]}-{serial[4:8]}" if len(serial) == 8 else serial
        maps_dir = os.path.join(self.app_dir, "maps")
        os.makedirs(maps_dir, exist_ok=True)
        file_name = f"Map_{safe_label}_{serial_short}.txt"
        file_path = os.path.join(maps_dir, file_name)

        # Remove older duplicate map files for the same serial when a drive is renamed.
        suffix = f"_{serial_short}.txt"
        try:
            for existing in os.listdir(maps_dir):
                if existing != file_name and existing.startswith("Map_") and existing.endswith(suffix):
                    try:
                        os.remove(os.path.join(maps_dir, existing))
                    except OSError:
                        pass
        except OSError:
            pass

        tmp_path = f"{file_path}.tmp_{os.getpid()}_{threading.get_ident()}"
        try:
            with open(tmp_path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(tree_text)
            os.replace(tmp_path, file_path)
        except OSError:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(tree_text)
        return file_path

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
