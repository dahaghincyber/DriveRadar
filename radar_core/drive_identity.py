# -*- coding: utf-8 -*-
"""Hardware drive identity and live plug/unplug detection.

On Windows the primary identity of a drive is its Volume Serial Number returned by
``GetVolumeInformationW`` together with the volume label. Drive letters are treated
as volatile mount points only: swapping USB drives can change letters, but the
hardware volume serial stays the same.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

DRIVE_UNKNOWN = 0
DRIVE_NO_ROOT_DIR = 1
DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
DRIVE_REMOTE = 4
DRIVE_CDROM = 5
DRIVE_RAMDISK = 6

DRIVE_TYPE_NAMES = {
    DRIVE_UNKNOWN: "unknown",
    DRIVE_NO_ROOT_DIR: "unknown",
    DRIVE_REMOVABLE: "removable",
    DRIVE_FIXED: "fixed",
    DRIVE_REMOTE: "network",
    DRIVE_CDROM: "cdrom",
    DRIVE_RAMDISK: "ramdisk",
}


@dataclass
class DriveInfo:
    """Identity of a mounted volume.

    ``mount_point`` is the current OS path (for example ``F:\\`` on Windows or a
    directory path used by tests). ``volume_serial`` is the stable identity key.
    """

    volume_serial: str
    label: str
    mount_point: str
    total_bytes: int = 0
    free_bytes: int = 0
    filesystem: str = ""
    drive_type: str = "unknown"
    is_online: bool = True

    @property
    def path(self) -> str:
        return self.mount_point

    @property
    def letter(self) -> str:
        drive, _ = os.path.splitdrive(self.mount_point)
        return drive.upper() if drive else ""

    @property
    def used_bytes(self) -> int:
        return max(0, int(self.total_bytes) - int(self.free_bytes))

    @property
    def used_pct(self) -> float:
        if not self.total_bytes:
            return 0.0
        return round((self.used_bytes / self.total_bytes) * 100.0, 1)

    @property
    def free_pct(self) -> float:
        if not self.total_bytes:
            return 0.0
        return round((max(0, int(self.free_bytes)) / self.total_bytes) * 100.0, 1)

    def to_dict(self) -> Dict:
        return {
            "volume_serial": self.volume_serial,
            "serial_short": self.volume_serial[:4] + "-" + self.volume_serial[4:8]
            if len(self.volume_serial) == 8
            else self.volume_serial,
            "label": self.label,
            "mount_point": self.mount_point,
            "letter": self.letter,
            "total_bytes": int(self.total_bytes),
            "free_bytes": int(self.free_bytes),
            "used_bytes": self.used_bytes,
            "used_pct": self.used_pct,
            "free_pct": self.free_pct,
            "filesystem": self.filesystem,
            "drive_type": self.drive_type,
            "is_online": bool(self.is_online),
        }


def _load_kernel32():
    if os.name != "nt":
        return None
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    k32.GetVolumePathNameW.restype = wintypes.BOOL

    k32.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    k32.GetVolumeInformationW.restype = wintypes.BOOL

    k32.GetDiskFreeSpaceExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    k32.GetDiskFreeSpaceExW.restype = wintypes.BOOL

    k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    k32.GetDriveTypeW.restype = wintypes.UINT

    k32.GetLogicalDriveStringsW.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
    k32.GetLogicalDriveStringsW.restype = wintypes.DWORD
    return k32


def _windows_volume_root(path: str) -> str:
    """Resolve the volume mount root (e.g. ``F:\\``) that contains ``path``."""
    k32 = _load_kernel32()
    abs_path = os.path.abspath(path)
    from ctypes import wintypes

    buf = ctypes.create_unicode_buffer(1024)
    if k32.GetVolumePathNameW(abs_path, buf, len(buf)):
        root = buf.value
        if root:
            if not root.endswith("\\"):
                root += "\\"
            return root
    drive, _ = os.path.splitdrive(abs_path)
    if drive:
        return drive.upper() + "\\"
    return abs_path


def _windows_volume_info(root: str) -> DriveInfo:
    k32 = _load_kernel32()
    from ctypes import wintypes

    norm_root = root
    if not norm_root.endswith("\\"):
        norm_root += "\\"

    label_buf = ctypes.create_unicode_buffer(261)
    fs_buf = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD(0)
    max_component = wintypes.DWORD(0)
    flags = wintypes.DWORD(0)

    ok = k32.GetVolumeInformationW(
        norm_root,
        label_buf,
        len(label_buf),
        ctypes.byref(serial),
        ctypes.byref(max_component),
        ctypes.byref(flags),
        fs_buf,
        len(fs_buf),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, f"GetVolumeInformationW failed for {norm_root}")

    free_avail = ctypes.c_ulonglong(0)
    total = ctypes.c_ulonglong(0)
    free_total = ctypes.c_ulonglong(0)
    ok_space = k32.GetDiskFreeSpaceExW(
        norm_root, ctypes.byref(free_avail), ctypes.byref(total), ctypes.byref(free_total)
    )
    if not ok_space:
        total_val = 0
        free_val = 0
    else:
        total_val = int(total.value)
        free_val = int(free_avail.value)

    drive_type_code = int(k32.GetDriveTypeW(norm_root))
    volume_serial = f"{int(serial.value):08X}"

    return DriveInfo(
        volume_serial=volume_serial,
        label=label_buf.value.strip(),
        mount_point=norm_root,
        total_bytes=total_val,
        free_bytes=free_val,
        filesystem=fs_buf.value.strip(),
        drive_type=DRIVE_TYPE_NAMES.get(drive_type_code, "unknown"),
        is_online=True,
    )


def _posix_volume_info(path: str) -> DriveInfo:
    abs_path = os.path.abspath(path)
    try:
        st = os.stat(abs_path)
        dev_id = str(getattr(st, "st_dev", ""))
        usage = shutil.disk_usage(abs_path)
        total = int(usage.total)
        free = int(usage.free)
    except OSError:
        dev_id = abs_path
        total = 0
        free = 0
    serial = hashlib.sha256(dev_id.encode("utf-8")).hexdigest()[:8].upper()
    label = os.path.basename(abs_path.rstrip(os.sep)) or "Root"
    return DriveInfo(
        volume_serial=serial,
        label=label,
        mount_point=abs_path,
        total_bytes=total,
        free_bytes=free,
        filesystem="posix",
        drive_type="fixed",
        is_online=True,
    )


def get_volume_info(path: str) -> DriveInfo:
    """Return hardware identity for the volume that contains ``path``.

    The returned ``mount_point`` is the volume root, not necessarily ``path``.
    """
    if not path:
        raise ValueError("path is required")
    abs_path = os.path.abspath(path)
    if not os.path.exists(abs_path):
        raise FileNotFoundError(abs_path)
    if os.name == "nt":
        root = _windows_volume_root(abs_path)
        return _windows_volume_info(root)
    return _posix_volume_info(abs_path)


def _list_windows_drives(include_network: bool = False, include_cdrom: bool = False) -> List[DriveInfo]:
    k32 = _load_kernel32()
    from ctypes import wintypes

    buf_len = 512
    buf = ctypes.create_unicode_buffer(buf_len)
    result_len = k32.GetLogicalDriveStringsW(buf_len, buf)
    if not result_len:
        return []

    # GetLogicalDriveStringsW fills a NUL-separated multi-string buffer and
    # returns the character count. buf.value truncates at the first NUL, which
    # hides every drive after the first one. When the buffer was too small,
    # re-allocate with the reported length, then slice the raw buffer (which
    # keeps embedded NULs) and split on NUL instead of using buf.value.
    if result_len >= buf_len:
        buf = ctypes.create_unicode_buffer(result_len + 2)
        result_len = k32.GetLogicalDriveStringsW(len(buf), buf)
        if not result_len:
            return []

    drives: List[DriveInfo] = []
    raw = buf[:result_len]
    roots = [p for p in raw.split("\x00") if p.strip()]
    for root in roots:
        root = root.strip()
        if not root:
            continue
        if not root.endswith("\\"):
            root += "\\"
        code = int(k32.GetDriveTypeW(root))
        if code in (DRIVE_UNKNOWN, DRIVE_NO_ROOT_DIR):
            continue
        if code == DRIVE_REMOTE and not include_network:
            continue
        if code == DRIVE_CDROM and not include_cdrom:
            continue
        try:
            info = _windows_volume_info(root)
        except OSError:
            continue
        if info.total_bytes <= 0 and code == DRIVE_REMOVABLE:
            continue
        drives.append(info)
    drives.sort(key=lambda d: d.mount_point.upper())
    return drives


def list_drives(include_network: bool = False, include_cdrom: bool = False) -> List[DriveInfo]:
    """Enumerate currently mounted drives with stable volume serial identities.

    Probes the operating system live, so plugging/unplugging a USB drive is
    reflected immediately. Drive letters are never used as identity keys.
    """
    if os.name == "nt":
        return _list_windows_drives(include_network=include_network, include_cdrom=include_cdrom)
    return [_posix_volume_info(os.path.abspath(os.sep))]


def find_drive_by_serial(serial: str, drives: Optional[List[DriveInfo]] = None) -> Optional[DriveInfo]:
    target = (serial or "").upper()
    pool = drives if drives is not None else list_drives()
    for drive in pool:
        if drive.volume_serial.upper() == target:
            return drive
    return None


def detect_drive_changes(
    previous: List[DriveInfo], current: List[DriveInfo]
) -> Dict[str, List[DriveInfo]]:
    prev_map = {d.volume_serial.upper(): d for d in previous}
    cur_map = {d.volume_serial.upper(): d for d in current}
    added = [d for key, d in cur_map.items() if key not in prev_map]
    removed = [d for key, d in prev_map.items() if key not in cur_map]
    return {"added": added, "removed": removed, "current": current}


class DriveWatcher:
    """Live USB plug/unplug detector based on periodic volume polling."""

    def __init__(
        self,
        include_network: bool = False,
        include_cdrom: bool = False,
        poll_callback=None,
    ):
        self.include_network = include_network
        self.include_cdrom = include_cdrom
        self._poll_callback = poll_callback
        self._previous: Dict[str, DriveInfo] = {}
        self.last_checked_at: Optional[datetime] = None

    def _probe(self) -> List[DriveInfo]:
        if self._poll_callback is not None:
            return list(self._poll_callback())
        return list_drives(
            include_network=self.include_network, include_cdrom=self.include_cdrom
        )

    def poll(self, current: Optional[List[DriveInfo]] = None) -> Dict:
        drives = list(current) if current is not None else self._probe()
        cur_map = {d.volume_serial.upper(): d for d in drives}
        added = [d for key, d in cur_map.items() if key not in self._previous]
        removed = [d for key, d in self._previous.items() if key not in cur_map]
        self._previous = cur_map
        self.last_checked_at = datetime.now()
        return {
            "connected": drives,
            "added": added,
            "removed": removed,
            "changed": bool(added or removed),
        }

    @property
    def previous_serials(self) -> List[str]:
        return sorted(self._previous.keys())
