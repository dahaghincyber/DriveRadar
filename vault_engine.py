# -*- coding: utf-8 -*-
"""
DriveRadar v2.0 - Core Archival Deduplication & Safety Engine
Designed for multi-terabyte cinema/documentary post-production archives on Windows.
"""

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
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

DEFAULT_PROTECTED_EXTS: Set[str] = {
    ".prproj", ".aep", ".drp", ".fcpxml", ".fcpbundle", ".xml", ".aaf", ".omf",
    ".edl", ".psd", ".psb", ".ai", ".eps", ".indd", ".srt", ".ass", ".ssa",
    ".vtt", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".pdf", ".txt",
    ".rtf", ".cube", ".3dl", ".look", ".mogrt", ".prfpset", ".ffx", ".sesx",
    ".als", ".cpr", ".ptx"
}

MEDIA_EXTS: Set[str] = {
    ".mp4", ".mov", ".mxf", ".mts", ".m2ts", ".avi", ".mkv", ".mpg", ".mpeg",
    ".r3d", ".braw", ".crm", ".ari", ".wmv", ".flv", ".webm", ".m4v", ".3gp",
    ".wav", ".mp3", ".aac", ".flac", ".aif", ".aiff", ".m4a", ".ogg", ".wma"
}

SKIP_DIR_NAMES: Set[str] = {
    "$recycle.bin", "system volume information", "$av_asw", ".mediaexplorer",
    ".trashes", ".spotlight-v100", "__macosx", "msocache", "recovery"
}

QUARANTINE_PREFIX = "_DRIVERADAR_QUARANTINE_"

CLEANUP_KEYWORDS = [
    "copied_", "collect", "transcoded_", "old", "backup", "back up", "bkp",
    "temp", "cache", "proxy", "proxies", "preview", "auto-save", "autosave",
    "تدوین اول", "کالکت", "بکاپ", "قدیمی", "قابل حذف", "حذف نمیشه", "موقت",
    "تکراری", "اضافی", "for colourist", "for colorist", "for sound"
]

MASTER_KEYWORDS = [
    "rush", "rushes", "راش", "final export", "master", "تدوین دوم",
    "new edit", "مستر", "اصلی", "خروجی نهایی", "01- rush", "02- rush", "2 rush"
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


def win_long_path(path: str) -> str:
    abs_p = os.path.abspath(path)
    if os.name == "nt":
        if abs_p.startswith("\\\\?\\"):
            return abs_p
        if abs_p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + abs_p[2:]
        return "\\\\?\\" + abs_p
    return abs_p


def strip_long_prefix(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def format_size(num_bytes: int) -> str:
    if num_bytes < 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(val) < 1024.0:
            return f"{val:.2f} {unit}" if unit in ("GB", "TB") else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.2f} PB"


def is_camera_generic_name(filename: str) -> bool:
    stem = Path(filename).stem
    for pat in CAMERA_NAME_PATTERNS:
        if pat.match(stem):
            return True
    return False


def compute_quick_hash(filepath: str, chunk_size: int = 65536) -> str:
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
            if cancel_event and cancel_event.is_set():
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
    local_probe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffprobe.exe")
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
                "-of", "default=noprint_wrappers=1:nokey=1", filepath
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


@dataclass
class ScanRoot:
    path: str
    role: str
    label: str = ""

    def __post_init__(self):
        self.path = os.path.abspath(self.path)
        if not self.label:
            self.label = os.path.basename(self.path) or self.path


@dataclass
class FileRecord:
    path: str
    name: str
    ext: str
    size: int
    mtime: float
    root_path: str
    role: str
    quick_hash: str = ""
    full_hash: str = ""
    is_protected: bool = False


@dataclass
class DuplicatePair:
    group_id: int
    sha256: str
    size: int
    master: FileRecord
    duplicate: FileRecord
    selected: bool = True
    reason: str = ""


@dataclass
class SuspectedTrimPair:
    filename: str
    larger_file: FileRecord
    smaller_file: FileRecord
    size_ratio_pct: float
    diagnosis: str
    larger_duration: Optional[float] = None
    smaller_duration: Optional[float] = None


@dataclass
class ScanReport:
    total_files_scanned: int = 0
    total_bytes_scanned: int = 0
    has_both_roles: bool = False
    exact_duplicates: List[DuplicatePair] = None
    unique_in_cleanup: List[FileRecord] = None
    suspected_trims: List[SuspectedTrimPair] = None
    protected_duplicates_skipped: List[DuplicatePair] = None
    errors: List[str] = None
    elapsed_sec: float = 0.0

    def __post_init__(self):
        if self.exact_duplicates is None:
            self.exact_duplicates = []
        if self.unique_in_cleanup is None:
            self.unique_in_cleanup = []
        if self.suspected_trims is None:
            self.suspected_trims = []
        if self.protected_duplicates_skipped is None:
            self.protected_duplicates_skipped = []
        if self.errors is None:
            self.errors = []


def score_keep_priority(rec: FileRecord) -> Tuple[int, int, int, float, str]:
    role_score = 100 if rec.role == "MASTER" else 0
    lower_path = rec.path.lower()
    kw_score = 0
    for kw in CLEANUP_KEYWORDS:
        if kw in lower_path:
            kw_score -= 20
    for kw in MASTER_KEYWORDS:
        if kw in lower_path:
            kw_score += 10
    depth_score = -len(Path(rec.path).parts)
    mtime_score = -rec.mtime
    return (role_score, kw_score, depth_score, mtime_score, rec.path)


class ScannerEngine:
    def __init__(
        self,
        protected_exts: Optional[Set[str]] = None,
        protect_enabled: bool = True,
        min_size_bytes: int = 0,
    ):
        self.protected_exts = protected_exts if protected_exts is not None else set(DEFAULT_PROTECTED_EXTS)
        self.protect_enabled = protect_enabled
        self.min_size_bytes = min_size_bytes

    def _walk_roots(
        self,
        roots: List[ScanRoot],
        cancel_event: Optional[threading.Event],
        progress_cb: Optional[Callable[[str, float, str], None]],
        errors: List[str],
    ) -> List[FileRecord]:
        records: List[FileRecord] = []
        seen_real_paths: Set[str] = set()

        for root in roots:
            if cancel_event and cancel_event.is_set():
                break
            if not os.path.exists(win_long_path(root.path)):
                errors.append(f"مسیر یافت نشد: {root.path}")
                continue

            if progress_cb:
                progress_cb("فهرست‌برداری فایل‌ها", 5.0, root.path)

            count = 0
            for dirpath, dirnames, filenames in os.walk(win_long_path(root.path), topdown=True):
                if cancel_event and cancel_event.is_set():
                    break
                dirnames[:] = [
                    d for d in dirnames
                    if d.lower() not in SKIP_DIR_NAMES and not d.startswith(QUARANTINE_PREFIX)
                ]
                for fname in filenames:
                    if cancel_event and cancel_event.is_set():
                        break
                    full_lp = os.path.join(dirpath, fname)
                    clean_path = strip_long_prefix(full_lp)
                    norm_key = os.path.normcase(clean_path)
                    if norm_key in seen_real_paths:
                        continue
                    seen_real_paths.add(norm_key)
                    try:
                        st = os.stat(full_lp)
                        if st.st_size < self.min_size_bytes or st.st_size == 0:
                            continue
                        ext = os.path.splitext(fname)[1].lower()
                        is_prot = self.protect_enabled and (ext in self.protected_exts)
                        records.append(
                            FileRecord(
                                path=clean_path,
                                name=fname,
                                ext=ext,
                                size=st.st_size,
                                mtime=st.st_mtime,
                                root_path=root.path,
                                role=root.role,
                                is_protected=is_prot,
                            )
                        )
                        count += 1
                        if progress_cb and count % 400 == 0:
                            progress_cb(f"فهرست‌برداری فایل‌ها ({len(records):,} فایل)", 10.0, fname)
                    except Exception as e:
                        errors.append(f"خطای خواندن {clean_path}: {e}")
        return records

    def scan(
        self,
        roots: List[ScanRoot],
        cancel_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> ScanReport:
        t0 = time.time()
        report = ScanReport()
        has_both_roles = any(r.role == "MASTER" for r in roots) and any(r.role == "CLEANUP" for r in roots)
        report.has_both_roles = has_both_roles

        records = self._walk_roots(roots, cancel_event, progress_cb, report.errors)
        report.total_files_scanned = len(records)
        report.total_bytes_scanned = sum(r.size for r in records)

        if cancel_event and cancel_event.is_set():
            report.elapsed_sec = time.time() - t0
            return report

        size_groups: Dict[int, List[FileRecord]] = defaultdict(list)
        for rec in records:
            size_groups[rec.size].append(rec)

        same_size_candidates = [grp for grp in size_groups.values() if len(grp) > 1]
        total_q_files = sum(len(g) for g in same_size_candidates)

        quick_groups: Dict[Tuple[int, str], List[FileRecord]] = defaultdict(list)
        done_q = 0
        for grp in same_size_candidates:
            for rec in grp:
                if cancel_event and cancel_event.is_set():
                    report.elapsed_sec = time.time() - t0
                    return report
                try:
                    rec.quick_hash = compute_quick_hash(rec.path)
                    quick_groups[(rec.size, rec.quick_hash)].append(rec)
                except Exception as e:
                    report.errors.append(f"خطای هش سریع {rec.path}: {e}")
                done_q += 1
                if progress_cb and total_q_files > 0 and (done_q % 10 == 0 or done_q == total_q_files):
                    pct = 15.0 + 35.0 * (done_q / total_q_files)
                    progress_cb(f"بررسی سریع ۳-نقطه‌ای ({done_q:,} از {total_q_files:,})", pct, rec.name)

        quick_candidates = [grp for grp in quick_groups.values() if len(grp) > 1]
        total_full_bytes = sum(r.size for grp in quick_candidates for r in grp)
        hashed_bytes = 0

        sha_groups: Dict[str, List[FileRecord]] = defaultdict(list)
        for grp in quick_candidates:
            for rec in grp:
                if cancel_event and cancel_event.is_set():
                    report.elapsed_sec = time.time() - t0
                    return report
                if progress_cb and total_full_bytes > 0:
                    pct = 50.0 + 45.0 * (hashed_bytes / total_full_bytes)
                    progress_cb("تایید بایت‌به‌بایت SHA-256", pct, rec.name)
                try:
                    full_h = compute_full_sha256(rec.path, cancel_event=cancel_event)
                    if full_h is None:
                        report.elapsed_sec = time.time() - t0
                        return report
                    rec.full_hash = full_h
                    sha_groups[full_h].append(rec)
                except Exception as e:
                    report.errors.append(f"خطای SHA-256 {rec.path}: {e}")
                hashed_bytes += rec.size

        duplicate_paths: Set[str] = set()
        group_id = 0

        for sha, grp in sha_groups.items():
            if len(grp) < 2:
                continue
            group_id += 1
            grp_sorted = sorted(grp, key=score_keep_priority, reverse=True)
            master_rec = grp_sorted[0]

            for dup_rec in grp_sorted[1:]:
                reason = self._explain_choice(master_rec, dup_rec)
                pair = DuplicatePair(
                    group_id=group_id,
                    sha256=sha,
                    size=dup_rec.size,
                    master=master_rec,
                    duplicate=dup_rec,
                    selected=not dup_rec.is_protected,
                    reason=reason,
                )
                if dup_rec.is_protected:
                    report.protected_duplicates_skipped.append(pair)
                else:
                    report.exact_duplicates.append(pair)
                    duplicate_paths.add(dup_rec.path)

        if has_both_roles:
            for rec in records:
                if rec.role == "CLEANUP" and rec.path not in duplicate_paths:
                    if rec.full_hash and any(
                        other.role == "MASTER" for other in sha_groups.get(rec.full_hash, [])
                    ):
                        continue
                    report.unique_in_cleanup.append(rec)

        if progress_cb:
            progress_cb("تحلیل همنام‌های غیرهمسان (تریم پریمیر / دوربین)", 96.0, "")
        report.suspected_trims = self._detect_suspected_trims(records, duplicate_paths)

        report.exact_duplicates.sort(key=lambda p: p.size, reverse=True)
        report.unique_in_cleanup.sort(key=lambda r: r.size, reverse=True)
        report.suspected_trims.sort(key=lambda t: t.larger_file.size, reverse=True)

        report.elapsed_sec = time.time() - t0
        if progress_cb:
            progress_cb("بررسی با موفقیت کامل شد", 100.0, "")
        return report

    def _explain_choice(self, master: FileRecord, dup: FileRecord) -> str:
        if master.role == "MASTER" and dup.role == "CLEANUP":
            return "در مسیر اصلی موجود است"
        m_low = master.path.lower()
        d_low = dup.path.lower()
        for kw in CLEANUP_KEYWORDS:
            if kw in d_low and kw not in m_low:
                return f"پوشه حاوی «{kw}»"
        return "تطبیق ۱۰۰٪ یکسان — مسیر اصلی‌تر حفظ شد"

    def _detect_suspected_trims(
        self,
        records: List[FileRecord],
        duplicate_paths: Set[str],
    ) -> List[SuspectedTrimPair]:
        by_name: Dict[str, List[FileRecord]] = defaultdict(list)
        for rec in records:
            if rec.ext in MEDIA_EXTS and rec.path not in duplicate_paths:
                by_name[rec.name.lower()].append(rec)

        suspected: List[SuspectedTrimPair] = []
        for fname_lower, grp in by_name.items():
            if len(grp) < 2:
                continue
            unique_by_content: List[FileRecord] = []
            seen_hashes: Set[str] = set()
            for r in sorted(grp, key=lambda x: x.size, reverse=True):
                key = r.full_hash if r.full_hash else f"sz:{r.size}:p:{r.path}"
                if key not in seen_hashes:
                    seen_hashes.add(key)
                    unique_by_content.append(r)

            if len(unique_by_content) < 2:
                continue

            largest = unique_by_content[0]
            for other in unique_by_content[1:]:
                ratio = 100.0 if largest.size == other.size else (other.size / largest.size) * 100.0 if largest.size > 0 else 0.0
                other_is_collect = (
                    other.role == "CLEANUP"
                    or any(kw in other.path.lower() for kw in ("copied_", "collect", "transcoded_", "کالکت"))
                )
                largest_is_collect = (
                    largest.role == "CLEANUP"
                    or any(kw in largest.path.lower() for kw in ("copied_", "collect", "transcoded_", "کالکت"))
                )
                generic_cam = is_camera_generic_name(largest.name)

                if other_is_collect and not largest_is_collect and ratio < 95.0:
                    diag = "احتمال بسیار بالا: تریم پریمیر (راش بزرگ‌تر را حتماً نگه دار)"
                elif generic_cam:
                    diag = "هشدار نام دوربین: احتمالاً دو راش کاملاً متفاوت — حذف نکنید"
                elif ratio < 95.0:
                    diag = "همنام با حجم متفاوت (احتمال تریم یا خروجی مجدد)"
                else:
                    diag = "همنام با حجم نزدیک ولی محتوای متفاوت"

                suspected.append(
                    SuspectedTrimPair(
                        filename=largest.name,
                        larger_file=largest,
                        smaller_file=other,
                        size_ratio_pct=round(ratio, 1),
                        diagnosis=diag,
                    )
                )
        return suspected


class QuarantineManager:
    def __init__(self, app_manifests_dir: Optional[str] = None):
        if app_manifests_dir is None:
            app_manifests_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manifests")
        self.app_manifests_dir = app_manifests_dir
        os.makedirs(self.app_manifests_dir, exist_ok=True)

    def list_manifests(self) -> List[Dict]:
        items = []
        if not os.path.exists(self.app_manifests_dir):
            return items
        for fn in sorted(os.listdir(self.app_manifests_dir), reverse=True):
            if not fn.endswith(".json"):
                continue
            full = os.path.join(self.app_manifests_dir, fn)
            try:
                with open(full, "r", encoding="utf-8") as f:
                    data = json.load(f)
                items.append({
                    "filename": fn,
                    "path": full,
                    "created_at": data.get("created_at", "")[:19].replace("T", " "),
                    "moved_count": data.get("moved_count", 0),
                    "total_bytes": data.get("total_bytes_quarantined", 0),
                    "total_size_fmt": format_size(data.get("total_bytes_quarantined", 0)),
                })
            except Exception:
                items.append({
                    "filename": fn,
                    "path": full,
                    "created_at": "—",
                    "moved_count": 0,
                    "total_bytes": 0,
                    "total_size_fmt": "—",
                })
        return items

    def execute_quarantine(
        self,
        pairs: List[DuplicatePair],
        reverify_master: bool = True,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        moved_entries = []
        skipped_entries = []
        errors = []
        total_freed = 0

        active_pairs = [p for p in pairs if p.selected]
        total = len(active_pairs)

        for idx, pair in enumerate(active_pairs, start=1):
            if progress_cb and total > 0:
                progress_cb(f"انتقال به قرنطینه ({idx:,} از {total:,})", (idx / total) * 100.0, pair.duplicate.name)

            dup_path = pair.duplicate.path
            master_path = pair.master.path
            dup_lp = win_long_path(dup_path)
            master_lp = win_long_path(master_path)

            if os.path.normcase(os.path.abspath(dup_path)) == os.path.normcase(os.path.abspath(master_path)):
                skipped_entries.append({"path": dup_path, "reason": "مسیر اصلی و تکراری یکسان است"})
                continue

            if reverify_master:
                if not os.path.exists(master_lp):
                    skipped_entries.append({"path": dup_path, "reason": "نسخه اصلی در دسترس نیست (توقف ایمنی)"})
                    continue
                try:
                    if os.path.getsize(master_lp) != pair.size:
                        skipped_entries.append({"path": dup_path, "reason": "حجم نسخه اصلی تغییر کرده است"})
                        continue
                    if pair.master.quick_hash and compute_quick_hash(master_path) != pair.master.quick_hash:
                        skipped_entries.append({"path": dup_path, "reason": "هش نسخه اصلی تغییر کرده است"})
                        continue
                except Exception as e:
                    skipped_entries.append({"path": dup_path, "reason": f"خطا در تایید نسخه اصلی: {e}"})
                    continue

            if not os.path.exists(dup_lp):
                skipped_entries.append({"path": dup_path, "reason": "فایل تکراری قبلاً جابه‌جا شده است"})
                continue

            drive, tail = os.path.splitdrive(os.path.abspath(dup_path))
            rel_tail = tail.lstrip("\\/")
            if drive:
                q_root = os.path.join(drive + os.sep, f"{QUARANTINE_PREFIX}{timestamp}")
            else:
                q_root = os.path.join(os.path.dirname(os.path.abspath(pair.duplicate.root_path)), f"{QUARANTINE_PREFIX}{timestamp}")
                rel_tail = os.path.relpath(os.path.abspath(dup_path), os.path.dirname(os.path.abspath(pair.duplicate.root_path)))

            dest_path = os.path.join(q_root, rel_tail)
            dest_lp = win_long_path(dest_path)

            if os.path.exists(dest_lp):
                stem, ext = os.path.splitext(dest_path)
                dest_path = f"{stem}_dup{idx}{ext}"
                dest_lp = win_long_path(dest_path)

            try:
                os.makedirs(win_long_path(os.path.dirname(dest_path)), exist_ok=True)
                shutil.move(dup_lp, dest_lp)
                total_freed += pair.size
                moved_entries.append({
                    "original_path": dup_path,
                    "quarantine_path": dest_path,
                    "master_path": master_path,
                    "size": pair.size,
                    "sha256": pair.sha256,
                    "reason": pair.reason,
                })
            except Exception as e:
                errors.append(f"خطای انتقال {dup_path}: {e}")

        manifest = {
            "tool": "DriveRadar",
            "version": "2.0",
            "timestamp": timestamp,
            "created_at": datetime.now().isoformat(),
            "moved_count": len(moved_entries),
            "total_bytes_quarantined": total_freed,
            "skipped_count": len(skipped_entries),
            "errors": errors,
            "entries": moved_entries,
            "skipped": skipped_entries,
        }

        manifest_filename = f"undo_manifest_{timestamp}.json"
        app_manifest_path = os.path.join(self.app_manifests_dir, manifest_filename)
        with open(app_manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        q_roots_used = set()
        for entry in moved_entries:
            qp = entry["quarantine_path"]
            parts = Path(qp).parts
            for i, part in enumerate(parts):
                if part.startswith(QUARANTINE_PREFIX):
                    q_roots_used.add(os.path.join(*parts[:i + 1]))
                    break

        for qr in q_roots_used:
            try:
                with open(win_long_path(os.path.join(qr, manifest_filename)), "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

        return {
            "manifest_path": app_manifest_path,
            "quarantine_folders": sorted(q_roots_used),
            "moved_count": len(moved_entries),
            "total_bytes": total_freed,
            "total_size_fmt": format_size(total_freed),
            "skipped_count": len(skipped_entries),
            "errors": errors,
        }

    def undo_quarantine(
        self,
        manifest_path: str,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        with open(win_long_path(manifest_path), "r", encoding="utf-8") as f:
            manifest = json.load(f)

        entries = manifest.get("entries", [])
        restored = 0
        errors = []
        total = len(entries)

        for idx, entry in enumerate(entries, start=1):
            orig = entry["original_path"]
            qpath = entry["quarantine_path"]
            if progress_cb and total > 0:
                progress_cb(f"بازگردانی فایل‌ها ({idx:,} از {total:,})", (idx / total) * 100.0, os.path.basename(orig))
            q_lp = win_long_path(qpath)
            o_lp = win_long_path(orig)
            if not os.path.exists(q_lp):
                errors.append(f"فایل در قرنطینه یافت نشد: {qpath}")
                continue
            if os.path.exists(o_lp):
                errors.append(f"در مسیر اصلی فایلی با همین نام وجود دارد: {orig}")
                continue
            try:
                os.makedirs(win_long_path(os.path.dirname(orig)), exist_ok=True)
                shutil.move(q_lp, o_lp)
                restored += 1
            except Exception as e:
                errors.append(f"خطای بازگردانی {orig}: {e}")

        return {"restored_count": restored, "total_entries": total, "errors": errors}


class ArchiveCatalogDB:
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "driveradar_catalog.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS drives (
                    drive_label TEXT PRIMARY KEY,
                    root_path TEXT,
                    file_count INTEGER,
                    total_bytes INTEGER,
                    hash_mode TEXT,
                    indexed_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    drive_label TEXT,
                    full_path TEXT,
                    rel_path TEXT,
                    name TEXT,
                    ext TEXT,
                    size INTEGER,
                    mtime REAL,
                    quick_hash TEXT,
                    full_sha256 TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_size ON files(size)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_qhash ON files(size, quick_hash)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_sha ON files(full_sha256)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_drive ON files(drive_label)")

    def list_drives(self) -> List[Dict]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "SELECT drive_label, root_path, file_count, total_bytes, hash_mode, indexed_at FROM drives ORDER BY indexed_at DESC"
            )
            return [
                {
                    "drive_label": r[0],
                    "root_path": r[1],
                    "file_count": r[2],
                    "total_bytes": r[3],
                    "total_size_fmt": format_size(r[3]),
                    "hash_mode": "SHA-256 کامل" if r[4] == "FULL_SHA256" else "هش ۳-نقطه‌ای سریع",
                    "raw_mode": r[4],
                    "indexed_at": r[5],
                }
                for r in cur.fetchall()
            ]

    def delete_drive(self, drive_label: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM files WHERE drive_label = ?", (drive_label,))
            conn.execute("DELETE FROM drives WHERE drive_label = ?", (drive_label,))

    def index_drive(
        self,
        drive_label: str,
        root_path: str,
        compute_full: bool = True,
        min_size_bytes: int = 1024 * 1024,
        cancel_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        scanner = ScannerEngine(protect_enabled=False, min_size_bytes=min_size_bytes)
        errors: List[str] = []
        records = scanner._walk_roots([ScanRoot(root_path, "MASTER", drive_label)], cancel_event, progress_cb, errors)
        if cancel_event and cancel_event.is_set():
            return {"cancelled": True, "errors": errors}

        total_bytes = sum(r.size for r in records)
        done_bytes = 0
        rows = []

        for idx, rec in enumerate(records, start=1):
            if cancel_event and cancel_event.is_set():
                return {"cancelled": True, "errors": errors}
            try:
                q_h = compute_quick_hash(rec.path)
                f_h = ""
                if compute_full:
                    f_h = compute_full_sha256(rec.path, cancel_event=cancel_event) or ""
                    if cancel_event and cancel_event.is_set():
                        return {"cancelled": True, "errors": errors}
                rel_p = os.path.relpath(rec.path, os.path.abspath(root_path))
                rows.append((
                    drive_label, rec.path, rel_p, rec.name, rec.ext,
                    rec.size, rec.mtime, q_h, f_h
                ))
            except Exception as e:
                errors.append(f"خطای ثبت {rec.path}: {e}")
            done_bytes += rec.size
            if progress_cb and total_bytes > 0 and (idx % 5 == 0 or idx == len(records)):
                pct = 10.0 + 88.0 * (done_bytes / total_bytes)
                progress_cb(f"ثبت هارد «{drive_label}» ({idx:,} از {len(records):,})", pct, rec.name)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM files WHERE drive_label = ?", (drive_label,))
            conn.executemany(
                "INSERT INTO files (drive_label, full_path, rel_path, name, ext, size, mtime, quick_hash, full_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            total_indexed = sum(r[5] for r in rows)
            conn.execute(
                "INSERT OR REPLACE INTO drives (drive_label, root_path, file_count, total_bytes, hash_mode, indexed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    drive_label,
                    os.path.abspath(root_path),
                    len(rows),
                    total_indexed,
                    "FULL_SHA256" if compute_full else "QUICK_3PT",
                    datetime.now().strftime("%Y-%m-%d %H:%M"),
                ),
            )

        if progress_cb:
            progress_cb(f"ثبت «{drive_label}» کامل شد", 100.0, "")
        return {
            "cancelled": False,
            "file_count": len(rows),
            "total_bytes": total_indexed,
            "total_size_fmt": format_size(total_indexed),
            "errors": errors,
        }

    def compare_folder_against_catalog(
        self,
        target_path: str,
        exclude_drive_label: str = "",
        min_size_bytes: int = 1024 * 1024,
        cancel_event: Optional[threading.Event] = None,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        scanner = ScannerEngine(protect_enabled=True, min_size_bytes=min_size_bytes)
        errors: List[str] = []
        records = scanner._walk_roots([ScanRoot(target_path, "CLEANUP")], cancel_event, progress_cb, errors)
        if cancel_event and cancel_event.is_set():
            return {"cancelled": True, "matches": [], "unmatched": [], "errors": errors}

        matches = []
        unmatched = []

        with sqlite3.connect(self.db_path) as conn:
            total = len(records)
            for idx, rec in enumerate(records, start=1):
                if cancel_event and cancel_event.is_set():
                    return {"cancelled": True, "matches": matches, "unmatched": unmatched, "errors": errors}
                if progress_cb and total > 0 and (idx % 10 == 0 or idx == total):
                    progress_cb(f"مقایسه با بانک آفلاین ({idx:,} از {total:,})", (idx / total) * 100.0, rec.name)

                cur = conn.execute(
                    "SELECT drive_label, full_path, quick_hash, full_sha256 FROM files WHERE size = ? AND drive_label != ?",
                    (rec.size, exclude_drive_label),
                )
                db_rows = cur.fetchall()
                if not db_rows:
                    unmatched.append(rec)
                    continue

                try:
                    q_h = compute_quick_hash(rec.path)
                except Exception as e:
                    errors.append(f"خطای هش سریع {rec.path}: {e}")
                    unmatched.append(rec)
                    continue

                q_matches = [r for r in db_rows if r[2] == q_h]
                if not q_matches:
                    unmatched.append(rec)
                    continue

                full_sha_candidates = [r for r in q_matches if r[3]]
                if full_sha_candidates:
                    f_h = compute_full_sha256(rec.path, cancel_event=cancel_event)
                    if f_h is None:
                        return {"cancelled": True, "matches": matches, "unmatched": unmatched, "errors": errors}
                    exact = [r for r in full_sha_candidates if r[3] == f_h]
                    if exact:
                        matches.append({
                            "file": rec,
                            "matched_drive": exact[0][0],
                            "matched_path": exact[0][1],
                            "verification": "تطبیق قطعی SHA-256",
                            "sha256": f_h,
                        })
                    else:
                        unmatched.append(rec)
                else:
                    matches.append({
                        "file": rec,
                        "matched_drive": q_matches[0][0],
                        "matched_path": q_matches[0][1],
                        "verification": "هش ۳-نقطه‌ای (بدون SHA-256)",
                        "sha256": "",
                    })

        return {"cancelled": False, "matches": matches, "unmatched": unmatched, "errors": errors}


def export_report_csv(report: ScanReport, csv_path: str):
    with open(win_long_path(csv_path), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "دسته‌بندی", "نام فایل", "حجم (بایت)", "حجم خوانا",
            "مسیر نسخه اصلی (حفظ می‌شود)", "مسیر نسخه هدف / بررسی",
            "توضیح / تشخیص", "SHA-256"
        ])
        for p in report.exact_duplicates:
            writer.writerow([
                "تکراری قطعی (قابل قرنطینه)", p.duplicate.name, p.size, format_size(p.size),
                p.master.path, p.duplicate.path, p.reason, p.sha256
            ])
        for r in report.unique_in_cleanup:
            writer.writerow([
                "فایل یکتا در پوشه هدف (حفظ می‌شود)", r.name, r.size, format_size(r.size),
                "—", r.path, "نسخه دیگری در پوشه اصلی ندارد", r.full_hash
            ])
        for t in report.suspected_trims:
            writer.writerow([
                "همنام غیرهمسان (بررسی دستی)", t.filename, t.smaller_file.size,
                f"{format_size(t.smaller_file.size)} vs {format_size(t.larger_file.size)} ({t.size_ratio_pct}%)",
                t.larger_file.path, t.smaller_file.path, t.diagnosis, ""
            ])
        for p in report.protected_duplicates_skipped:
            writer.writerow([
                "فایل پروژه/سند محافظت‌شده", p.duplicate.name, p.size, format_size(p.size),
                p.master.path, p.duplicate.path, "به دلیل پسوند پروژه/سند محافظت شد", p.sha256
            ])
