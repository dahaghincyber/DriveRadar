# -*- coding: utf-8 -*-
"""Pure-Python drive mapper for DriveRadar.

Ports the legacy PowerShell mapping logic into a loop-protected iterative scanner:
* Skips reparse points / junctions and keeps a normalized visited path set.
* Ignores OS/Junk folders and folds noisy media cache children.
* Resolves per-folder Edit / Media / Name / Fallback dates.
* Formats dates as Gregorian or Persian Shamsi (pure-Python conversion).
* Renders compact ASCII tree maps: ``[Date] (Size) FolderName``.
"""

from __future__ import annotations

import os
import re
import stat as stat_module
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Dict, Iterator, List, Optional, Set, Tuple

QUARANTINE_PREFIX = "_DRIVERADAR_QUARANTINE_"

IGNORE_DIRS: Set[str] = {
    "$recycle.bin",
    "system volume information",
    "recovery",
    "config.msi",
    "$winreagent",
    "msocache",
    "$windows.~bt",
    "$windows.~ws",
    "perflogs",
    ".spotlight-v100",
    ".fseventsd",
    ".trashes",
    "__macosx",
    "$av_asw",
    ".mediaexplorer",
}

HIDE_CHILDREN: Set[str] = {
    "cacheclip",
    "peak files",
    "peaks data",
    "thumbnail media",
    "optimizedmedia",
    "render files",
    "adobe premiere pro audio previews",
    "adobe premiere pro video previews",
    "media cache",
    "media cache files",
    "node_modules",
    ".git",
    ".vs",
}

EDIT_EXTS: Set[str] = {
    ".prproj",
    ".aep",
    ".drp",
    ".psd",
    ".ai",
    ".srt",
    ".docx",
    ".xlsx",
}

MEDIA_EXTS: Set[str] = {
    ".mp4", ".mov", ".mxf", ".mts", ".m2ts", ".avi", ".mkv", ".mpg", ".mpeg",
    ".r3d", ".braw", ".crm", ".ari", ".wmv", ".flv", ".webm", ".m4v", ".3gp",
    ".wav", ".mp3", ".aac", ".flac", ".aif", ".aiff", ".m4a", ".ogg", ".wma",
}

MIN_VALID_YEAR = 2015

_JALALI_MONTH_DAYS = [31, 31, 31, 31, 31, 31, 30, 30, 30, 30, 30, 29, 30]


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
    if num_bytes is None or num_bytes < 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(val) < 1024.0:
            if unit == "B":
                return f"{int(val)} B"
            if unit in ("GB", "TB"):
                return f"{val:.2f} {unit}"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.2f} PB"


# ---------------------------------------------------------------------------
# Calendar conversion (pure Python, no external packages)
# ---------------------------------------------------------------------------

def _is_gregorian_leap(gy: int) -> bool:
    return (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """Convert a Gregorian date to Persian Shamsi (Jalali)."""
    date(gy, gm, gd)  # validate Gregorian date
    g_days_in_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + sum(g_days_in_month[: gm - 1])
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> Tuple[int, int, int]:
    """Convert a Persian Shamsi (Jalali) date to Gregorian."""
    if not (1 <= jm <= 12):
        raise ValueError("invalid Jalali month")
    if jd < 1:
        raise ValueError("invalid Jalali day")
    jy += 1595
    days = -355668 + (365 * jy) + ((jy // 33) * 8) + (((jy % 33) + 3) // 4) + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += ((jm - 7) * 30) + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    sal_a = [0, 31, 29 if _is_gregorian_leap(gy) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 13 and gd > sal_a[gm]:
        gd -= sal_a[gm]
        gm += 1
    try:
        date(gy, gm, gd)
    except ValueError as exc:
        raise ValueError("invalid Jalali date") from exc
    # Round-trip check rejects impossible days such as 1402/12/30 in a non-leap year.
    if gregorian_to_jalali(gy, gm, gd) != (jy - 1595, jm, jd):
        raise ValueError("invalid Jalali date")
    return gy, gm, gd


def format_date(dt: Optional[datetime], calendar: str = "shamsi") -> str:
    if dt is None:
        return "----/--/--"
    cal = (calendar or "shamsi").lower()
    if cal in ("shamsi", "jalali", "persian"):
        jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
        return f"{jy:04d}/{jm:02d}/{jd:02d}"
    return f"{dt.year:04d}/{dt.month:02d}/{dt.day:02d}"


# ---------------------------------------------------------------------------
# Date extraction
# ---------------------------------------------------------------------------

_JALALI_SEP_RE = r"(?<!\d)(139[0-9]|140[0-9])[.\-_,/](0?[1-9]|1[0-2])[.\-_,/](0?[1-9]|[12][0-9]|3[01])(?!\d)"
_JALALI_SHORT_RE = r"(?<!\d)(9[5-9])[.\-_,/](0?[1-9]|1[0-2])[.\-_,/](0?[1-9]|[12][0-9]|3[01])(?!\d)"
_GREG_SEP_RE = r"(?<!\d)(201[5-9]|202[0-9])[.\-_,/](0?[1-9]|1[0-2])[.\-_,/](0?[1-9]|[12][0-9]|3[01])(?!\d)"
_GREG_COMPACT8_RE = r"(?<!\d)(201[5-9]|202[0-9])(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])(?!\d)"
_GREG_COMPACT6_RE = r"(?<!\d)(1[5-9]|2[0-9])(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])(?!\d)"


def _search(pattern: str, text: str):
    import re

    return re.search(pattern, text)


def extract_date_from_name(name: str, now: Optional[datetime] = None) -> Optional[datetime]:
    """Extract a folder/file name date (Jalali 1390-1409 or Gregorian 2015-2029)."""
    if not name:
        return None

    m = _search(_JALALI_SEP_RE, name)
    if m:
        try:
            gy, gm, gd = jalali_to_gregorian(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return datetime(gy, gm, gd)
        except ValueError:
            pass

    m = _search(_JALALI_SHORT_RE, name)
    if m:
        try:
            gy, gm, gd = jalali_to_gregorian(1300 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return datetime(gy, gm, gd)
        except ValueError:
            pass

    m = _search(_GREG_SEP_RE, name)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    m = _search(_GREG_COMPACT8_RE, name)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    m = _search(_GREG_COMPACT6_RE, name)
    if m:
        try:
            return datetime(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    return None


def _is_valid_fs_date(dt: Optional[datetime], now: Optional[datetime] = None) -> bool:
    if dt is None:
        return False
    now = now or datetime.now()
    if dt.year < MIN_VALID_YEAR or dt.year > now.year:
        return False
    if (dt - now).total_seconds() > 86400:
        return False
    return True


def _dt_from_ts(ts: Optional[float]) -> Optional[datetime]:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(ts)
    except (OverflowError, OSError, ValueError):
        return None


def _dt_to_iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _dt_from_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Tree model
# ---------------------------------------------------------------------------

@dataclass
class ScannedFile:
    path: str
    rel_path: str
    name: str
    ext: str
    size: int
    mtime: float
    ctime: float = 0.0


@dataclass
class TreeNode:
    name: str
    full_path: str
    size: int = 0
    file_count: int = 0
    edit_date: Optional[datetime] = None
    media_date: Optional[datetime] = None
    name_date: Optional[datetime] = None
    fallback_date: Optional[datetime] = None
    last_write: Optional[datetime] = None
    children: List["TreeNode"] = field(default_factory=list)
    folded: bool = False

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "size": int(self.size),
            "file_count": int(self.file_count),
            "edit_date": _dt_to_iso(self.edit_date),
            "media_date": _dt_to_iso(self.media_date),
            "name_date": _dt_to_iso(self.name_date),
            "fallback_date": _dt_to_iso(self.fallback_date),
            "last_write": _dt_to_iso(self.last_write),
            "folded": bool(self.folded),
            "children": [c.to_dict() for c in self.children],
        }

    @classmethod
    def from_dict(cls, data: Dict, full_path: str = "") -> "TreeNode":
        node = cls(
            name=data.get("name", ""),
            full_path=full_path,
            size=int(data.get("size", 0)),
            file_count=int(data.get("file_count", 0)),
            edit_date=_dt_from_iso(data.get("edit_date")),
            media_date=_dt_from_iso(data.get("media_date")),
            name_date=_dt_from_iso(data.get("name_date")),
            fallback_date=_dt_from_iso(data.get("fallback_date")),
            last_write=_dt_from_iso(data.get("last_write")),
            folded=bool(data.get("folded", False)),
        )
        node.children = [cls.from_dict(c) for c in data.get("children", [])]
        return node


def tree_from_json(data: Dict) -> TreeNode:
    return TreeNode.from_dict(data)


def tree_from_folder_records(records: List[Dict], root_name: str = "") -> Optional[TreeNode]:
    """Reconstruct a ``TreeNode`` hierarchy from compact SQLite ``folders`` rows.

    Allows re-rendering tree maps in a different calendar (Shamsi/Gregorian)
    without storing a redundant multi-megabyte ``tree_json`` blob per drive.
    """
    if not records:
        return None
    root = TreeNode(name=root_name, full_path="")
    by_rel: Dict[str, TreeNode] = {"": root}
    ordered = sorted(records, key=lambda r: (int(r.get("depth", 0) or 0), r.get("rel_path", "")))
    for r in ordered:
        rel = (r.get("rel_path") or "").replace("\\", "/").strip("/")
        if not rel:
            continue
        node = TreeNode(
            name=r.get("name") or rel.rsplit("/", 1)[-1],
            full_path="",
            size=int(r.get("size", 0) or 0),
            file_count=int(r.get("file_count", 0) or 0),
            edit_date=_dt_from_iso(r.get("edit_date")),
            media_date=_dt_from_iso(r.get("media_date")),
            name_date=_dt_from_iso(r.get("name_date")),
            fallback_date=_dt_from_iso(r.get("fallback_date")),
            folded=bool(r.get("folded", 0)),
        )
        parent_rel = rel.rsplit("/", 1)[0] if "/" in rel else ""
        parent = by_rel.get(parent_rel)
        if parent is None:
            # Synthesize missing intermediate parents defensively.
            parts = parent_rel.split("/") if parent_rel else []
            cur_rel = ""
            parent = root
            for part in parts:
                cur_rel = f"{cur_rel}/{part}".strip("/")
                if cur_rel not in by_rel:
                    mid = TreeNode(name=part, full_path="")
                    parent.children.append(mid)
                    by_rel[cur_rel] = mid
                parent = by_rel[cur_rel]
        parent.children.append(node)
        by_rel[rel] = node
    return root


@dataclass
class TreeScanResult:
    root: Optional[TreeNode]
    files: List[ScannedFile] = field(default_factory=list)
    dir_count: int = 0
    file_count: int = 0
    errors: List[str] = field(default_factory=list)
    cancelled: bool = False
    elapsed_sec: float = 0.0

    def tree_to_json(self) -> Optional[Dict]:
        return self.root.to_dict() if self.root else None


def _is_reparse_point(path: str) -> bool:
    """Return True for Windows reparse points (junctions/symlinks) and POSIX symlinks."""
    try:
        if os.path.islink(path):
            return True
        if hasattr(os.path, "isjunction") and os.path.isjunction(path):
            return True
        st = os.lstat(win_long_path(path))
        attrs = getattr(st, "st_file_attributes", 0)
        reparse_flag = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if attrs & reparse_flag:
            return True
        if stat_module.S_ISLNK(getattr(st, "st_mode", 0)):
            return True
    except OSError:
        return True
    return False


def _entry_is_reparse(entry: os.DirEntry) -> bool:
    try:
        if entry.is_symlink():
            return True
        if hasattr(entry, "is_junction") and entry.is_junction():
            return True
        st = entry.stat(follow_symlinks=False)
        attrs = getattr(st, "st_file_attributes", 0)
        reparse_flag = getattr(stat_module, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if attrs & reparse_flag:
            return True
        if stat_module.S_ISLNK(getattr(st, "st_mode", 0)):
            return True
    except OSError:
        return True
    return False


def _normalize_key(path: str) -> str:
    try:
        resolved = os.path.realpath(os.path.abspath(path))
    except OSError:
        resolved = os.path.abspath(path)
    return os.path.normcase(resolved)


def _rel_posix(path: str, root: str) -> str:
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        rel = os.path.basename(path)
    if rel == ".":
        return ""
    return rel.replace(os.sep, "/")


def _process_dir_entries(
    node: TreeNode,
    root_path: str,
    collect_files: bool,
    min_size_bytes: int,
    files_out: List[ScannedFile],
    errors: List[str],
) -> List[os.DirEntry]:
    """Single scandir pass: collect file metadata and return candidate subdirectory entries."""
    try:
        with os.scandir(win_long_path(node.full_path)) as it:
            entries = list(it)
    except OSError as exc:
        errors.append(f"Dir access error in {node.full_path}: {exc}")
        return []

    dir_entries: List[os.DirEntry] = []
    now = datetime.now()

    for entry in entries:
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            continue
        if is_dir:
            if not _entry_is_reparse(entry):
                dir_entries.append(entry)
            continue
        if _entry_is_reparse(entry):
            continue
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError as exc:
            errors.append(f"File stat error in {node.full_path}: {exc}")
            continue

        clean_path = os.path.abspath(strip_long_prefix(entry.path))
        fname = entry.name
        fsize = int(st.st_size)
        node.size += fsize
        node.file_count += 1

        lw = _dt_from_ts(st.st_mtime)
        ct = _dt_from_ts(st.st_ctime)
        if lw is not None and lw.year > 1980:
            if node.fallback_date is None or lw < node.fallback_date:
                node.fallback_date = lw

        best: Optional[datetime] = None
        if _is_valid_fs_date(lw, now):
            best = lw
        if _is_valid_fs_date(ct, now) and (best is None or ct < best):
            best = ct

        if best is not None:
            ext = os.path.splitext(fname)[1].lower()
            if ext in EDIT_EXTS:
                if node.edit_date is None or best > node.edit_date:
                    node.edit_date = best
            else:
                if node.media_date is None or best < node.media_date:
                    node.media_date = best

        if collect_files and fsize >= min_size_bytes and fsize > 0:
            ext = os.path.splitext(fname)[1].lower()
            files_out.append(
                ScannedFile(
                    path=clean_path,
                    rel_path=_rel_posix(clean_path, root_path),
                    name=fname,
                    ext=ext,
                    size=fsize,
                    mtime=float(st.st_mtime),
                    ctime=float(st.st_ctime),
                )
            )
    return dir_entries


def scan_tree(
    root_path: str,
    collect_files: bool = False,
    min_size_bytes: int = 0,
    cancel_event: Optional[threading.Event] = None,
    progress_cb: Optional[Callable[[str, float, str], None]] = None,
    skip_win_sxs: bool = False,
) -> TreeScanResult:
    """Iteratively scan ``root_path`` in a single pass.

    Builds the folder tree with resolved dates and, when ``collect_files`` is True,
    returns metadata for every non-empty file encountered during the same pass.
    """
    t0 = time.time()
    abs_root = os.path.abspath(root_path)
    errors: List[str] = []
    files_out: List[ScannedFile] = []

    if not os.path.exists(win_long_path(abs_root)):
        errors.append(f"Path not found: {abs_root}")
        return TreeScanResult(root=None, errors=errors, elapsed_sec=time.time() - t0)

    try:
        root_st = os.stat(win_long_path(abs_root))
        root_last_write = _dt_from_ts(root_st.st_mtime)
    except OSError:
        root_last_write = None

    root_name = os.path.basename(abs_root.rstrip("\\/")) or abs_root
    root_node = TreeNode(
        name=root_name,
        full_path=abs_root,
        name_date=extract_date_from_name(root_name),
        last_write=root_last_write,
    )

    visited: Set[str] = {_normalize_key(abs_root)}
    # (node, state) where state 0 = enter/expand, 1 = exit/aggregate
    stack: List[Tuple[TreeNode, int]] = [(root_node, 0)]
    dir_count = 0
    last_progress = 0.0
    cancelled = False

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        node, state = stack.pop()

        if state == 0:
            dir_count += 1
            if progress_cb:
                now_t = time.time()
                if now_t - last_progress >= 0.25:
                    last_progress = now_t
                    clean_p = node.full_path
                    if len(clean_p) > 70:
                        clean_p = "..." + clean_p[-67:]
                    progress_cb("Mapping folders", 0.0, clean_p)

            dir_entries = _process_dir_entries(
                node,
                abs_root,
                collect_files,
                min_size_bytes,
                files_out,
                errors,
            )
            if node.name and node.name.lower() in HIDE_CHILDREN:
                node.folded = True
            node.name_date = extract_date_from_name(node.name)

            dir_entries.sort(key=lambda e: e.name.lower())
            children: List[TreeNode] = []
            for entry in dir_entries:
                name_low = entry.name.lower()
                if name_low in IGNORE_DIRS or name_low.startswith(QUARANTINE_PREFIX.lower()):
                    continue
                if skip_win_sxs and name_low == "winsxs":
                    # Skip the Windows component store (WinSxS) on system drives so
                    # accidental C:\ scans never waste hours hashing OS hardlinks.
                    continue
                child_path = os.path.abspath(strip_long_prefix(entry.path))
                key = _normalize_key(child_path)
                if key in visited:
                    continue
                visited.add(key)
                try:
                    st = entry.stat(follow_symlinks=False)
                    lw = _dt_from_ts(st.st_mtime)
                except OSError:
                    lw = None
                child = TreeNode(
                    name=entry.name,
                    full_path=child_path,
                    last_write=lw,
                    name_date=extract_date_from_name(entry.name),
                )
                children.append(child)
            node.children = children

            # Aggregation happens after children are processed.
            stack.append((node, 1))
            for child in reversed(children):
                stack.append((child, 0))
        else:
            for child in node.children:
                node.size += child.size
                node.file_count += child.file_count
                if child.edit_date is not None:
                    if node.edit_date is None or child.edit_date > node.edit_date:
                        node.edit_date = child.edit_date
                if child.media_date is not None:
                    if node.media_date is None or child.media_date < node.media_date:
                        node.media_date = child.media_date
                if child.name_date is not None:
                    if node.name_date is None or child.name_date < node.name_date:
                        node.name_date = child.name_date
                if child.fallback_date is not None:
                    if node.fallback_date is None or child.fallback_date < node.fallback_date:
                        node.fallback_date = child.fallback_date
            if node.name and node.name.lower() in HIDE_CHILDREN:
                node.children = []
                node.folded = True

    return TreeScanResult(
        root=root_node,
        files=files_out,
        dir_count=dir_count,
        file_count=root_node.file_count,
        errors=errors,
        cancelled=cancelled,
        elapsed_sec=time.time() - t0,
    )


def _entry_is_safe_dir(entry: os.DirEntry) -> bool:
    try:
        if not entry.is_dir(follow_symlinks=False):
            return False
    except OSError:
        return False
    if _entry_is_reparse(entry):
        return False
    return True


def iter_tree_nodes(root: Optional[TreeNode], base_rel: str = "") -> Iterator[Tuple[TreeNode, str, int]]:
    """Yield (node, rel_path, depth) for every descendant folder of ``root``.

    The root node itself is not yielded. ``rel_path`` uses forward slashes.
    """
    if root is None:
        return
    stack: List[Tuple[TreeNode, str, int]] = []
    for child in reversed(root.children):
        stack.append((child, f"{base_rel}/{child.name}".strip("/"), 1))
    while stack:
        node, rel_path, depth = stack.pop()
        yield node, rel_path, depth
        for child in reversed(node.children):
            stack.append((child, f"{rel_path}/{child.name}", depth + 1))


def _date_label(node: TreeNode, calendar: str) -> str:
    fmt = lambda d: format_date(d, calendar)
    if node.edit_date is not None and node.media_date is not None:
        if (node.edit_date - node.media_date).days > 365:
            return f"[{fmt(node.edit_date)} Edit | Media: {fmt(node.media_date)}]"
        return f"[{fmt(node.media_date)}]"
    if node.media_date is not None:
        return f"[{fmt(node.media_date)}]"
    if node.edit_date is not None:
        return f"[{fmt(node.edit_date)} Edit]"
    if node.name_date is not None:
        return f"[{fmt(node.name_date)} Name]"
    if node.fallback_date is not None:
        return f"[{fmt(node.fallback_date)} ?]"
    if node.last_write is not None:
        return f"[{fmt(node.last_write)} ?]"
    return f"[{fmt(None)} ?]"


def render_tree(
    root: Optional[TreeNode],
    calendar: str = "shamsi",
    max_depth: Optional[int] = None,
    max_lines: Optional[int] = None,
) -> str:
    """Render compact ASCII tree lines with ``├──``, ``└──`` and ``│`` connectors."""
    if root is None or not root.children:
        return ""

    lines: List[str] = []

    # Iterative rendering to avoid recursion limits on very deep trees.
    stack: List[Tuple[TreeNode, str, bool, int]] = []
    for idx in range(len(root.children) - 1, -1, -1):
        child = root.children[idx]
        stack.append((child, "", idx == len(root.children) - 1, 1))
    while stack:
        node, prefix, is_last, depth = stack.pop()
        if max_depth is not None and depth > max_depth:
            continue
        if max_lines is not None and len(lines) >= max_lines:
            break
        conn = "└── " if is_last else "├── "
        label = _date_label(node, calendar)
        lines.append(f"{prefix}{conn}{label} ({format_size(node.size)}) {node.name}")
        if node.children and not node.folded and (max_depth is None or depth < max_depth):
            child_prefix = prefix + ("    " if is_last else "│   ")
            for idx in range(len(node.children) - 1, -1, -1):
                child = node.children[idx]
                stack.append((child, child_prefix, idx == len(node.children) - 1, depth + 1))

    if max_lines is not None and len(lines) >= max_lines:
        lines.append("... (truncated)")
    return "\n".join(lines)


def render_full_map(
    root: Optional[TreeNode],
    header_lines: Optional[List[str]] = None,
    calendar: str = "shamsi",
    max_depth: Optional[int] = None,
    max_lines: Optional[int] = None,
) -> str:
    parts: List[str] = []
    if header_lines:
        parts.extend(header_lines)
        parts.append("")
    tree_text = render_tree(root, calendar=calendar, max_depth=max_depth, max_lines=max_lines)
    if tree_text:
        parts.append(tree_text)
    return "\n".join(parts)


def collect_folder_records(root: Optional[TreeNode]) -> List[Dict]:
    """Flatten descendant folders into serializable records for catalog storage."""
    records: List[Dict] = []
    if root is None:
        return records
    for node, rel_path, depth in iter_tree_nodes(root):
        records.append(
            {
                "rel_path": rel_path,
                "name": node.name,
                "size": int(node.size),
                "file_count": int(node.file_count),
                "depth": depth,
                "edit_date": _dt_to_iso(node.edit_date),
                "media_date": _dt_to_iso(node.media_date),
                "name_date": _dt_to_iso(node.name_date),
                "fallback_date": _dt_to_iso(node.fallback_date),
                "folded": bool(node.folded),
            }
        )
    return records


# ---------------------------------------------------------------------------
# Smart summary tree (depth-limited, breadth-first, noisy/empty collapsed)
# ---------------------------------------------------------------------------

NOISY_FOLDER_PATTERNS = (
    "adobe premiere pro auto-save",
    "audio previews",
    "video previews",
    "peak files",
    "cacheclip",
    "zoom00*",
    "folder0*",
    "m4root",
    "avchd",
    "bdmv",
    "clipinf",
    "thumbnl",
    "nls",
    "locales",
)

_TREE_LINE_RE = re.compile(
    r"^(?P<prefix>(?:(?:│   |    ))*)(?:├── |└── )"
    r"(?:\[[^\]]*\]\s*)?\((?P<size>[^)]*)\)\s*(?P<name>.*)$"
)


def is_noisy_folder_name(name: str) -> bool:
    """True for noisy tool/camera cache leaf folders that should be collapsed."""
    low = (name or "").strip().lower()
    if not low:
        return False
    from fnmatch import fnmatchcase

    for pat in NOISY_FOLDER_PATTERNS:
        if pat == low:
            return True
        if "*" in pat or "?" in pat:
            if fnmatchcase(low, pat):
                return True
        elif pat in low:
            # e.g. "Adobe Premiere Pro Audio Previews" contains "audio previews"
            return True
    return False


def _parse_fmt_size(text: str) -> int:
    raw = (text or "").strip()
    if not raw:
        return 0
    parts = raw.split()
    try:
        val = float(parts[0])
    except (ValueError, IndexError):
        return 0
    unit = (parts[1] if len(parts) > 1 else "B").upper()
    mult = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4, "PB": 1024 ** 5}.get(unit, 1)
    return int(val * mult)


def tree_from_tree_map(tree_map: str) -> Optional[TreeNode]:
    """Reconstruct a lightweight ``TreeNode`` hierarchy from rendered ASCII lines."""
    if not tree_map or not tree_map.strip():
        return None
    root = TreeNode(name="", full_path="")
    stack: Dict[int, TreeNode] = {0: root}
    for line in tree_map.splitlines():
        m = _TREE_LINE_RE.match(line)
        if not m:
            continue
        prefix = m.group("prefix") or ""
        depth = (len(prefix) // 4) + 1
        size = _parse_fmt_size(m.group("size"))
        node = TreeNode(
            name=(m.group("name") or "").strip(),
            full_path="",
            size=size,
            file_count=1 if size > 0 else 0,
        )
        parent = stack.get(depth - 1, root)
        parent.children.append(node)
        stack[depth] = node
        for k in [k for k in stack if k > depth]:
            del stack[k]
    return root


def render_summary_tree(
    tree,
    calendar: str = "shamsi",
    max_depth: int = 3,
) -> str:
    """Render a compact breadth-first project tree for online-LLM briefs.

    * Breadth-first order guarantees EVERY top-level and second-level folder is
      included with zero mid-drive truncation.
    * ``max_depth=3`` keeps root projects + two sub-levels.
    * 0-byte empty folders are skipped.
    * Noisy tool/camera leaf folders are collapsed into one summary count line.
    """
    if tree is None:
        return ""
    if isinstance(tree, str):
        root = tree_from_tree_map(tree)
    else:
        root = tree
    if root is None or not root.children:
        return ""

    from collections import deque

    queue: deque = deque()
    for child in sorted(root.children, key=lambda n: n.name.lower()):
        queue.append((child, 1))

    lines: List[str] = []
    noisy_count = 0
    noisy_names: List[str] = []
    empty_count = 0
    while queue:
        node, depth = queue.popleft()
        if depth > max_depth:
            continue
        if is_noisy_folder_name(node.name):
            noisy_count += 1
            if len(noisy_names) < 8:
                noisy_names.append(node.name)
            continue
        if int(node.size or 0) <= 0 and int(node.file_count or 0) <= 0:
            empty_count += 1
            continue
        indent = "    " * (depth - 1)
        label = _date_label(node, calendar)
        lines.append(f"{indent}├── {label} ({format_size(node.size)}) {node.name}")
        if depth < max_depth and not node.folded:
            for child in sorted(node.children, key=lambda n: n.name.lower()):
                queue.append((child, depth + 1))

    if noisy_count or empty_count:
        parts: List[str] = []
        if noisy_count:
            sample = ", ".join(noisy_names)
            if noisy_count > len(noisy_names):
                sample += ", …"
            parts.append(f"{noisy_count} noisy tool/camera folder(s) collapsed: {sample}")
        if empty_count:
            parts.append(f"{empty_count} empty 0-byte folder(s) skipped")
        lines.append("... (" + "; ".join(parts) + ")")
    return "\n".join(lines)
