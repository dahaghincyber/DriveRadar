# -*- coding: utf-8 -*-
"""Tests for Windows drive enumeration in radar_core/drive_identity.py."""
from unittest import mock

from radar_core.drive_identity import DriveInfo, _list_windows_drives

MULTI_DRIVE_BUFFER = "C:\\\x00D:\\\x00F:\\\x00\x00"


def _fake_k32(multi_buffer: str = MULTI_DRIVE_BUFFER, first_call_len=None):
    k32 = mock.Mock()
    state = {"calls": 0}

    def impl(buf_len, buf):
        state["calls"] += 1
        if state["calls"] == 1 and first_call_len is not None:
            return first_call_len
        buf[: len(multi_buffer)] = multi_buffer
        return len(multi_buffer)

    k32.GetLogicalDriveStringsW.side_effect = impl
    k32.GetDriveTypeW.return_value = 3  # DRIVE_FIXED
    return k32


def _fake_volume_info(root: str) -> DriveInfo:
    return DriveInfo(
        volume_serial="SERIAL" + root[0],
        label=f"Drive {root[0]}",
        mount_point=root,
        total_bytes=100 * 1024**3,
        free_bytes=50 * 1024**3,
        filesystem="NTFS",
        drive_type="fixed",
        is_online=True,
    )


def test_list_windows_drives_returns_all_drives_not_only_first():
    """GetLogicalDriveStringsW returns a NUL-separated multi-string; every drive
    must be returned, not only the first drive before the initial NUL."""
    with mock.patch("radar_core.drive_identity._load_kernel32") as mock_load, \
            mock.patch("radar_core.drive_identity._windows_volume_info",
                       side_effect=_fake_volume_info) as mock_info:
        mock_load.return_value = _fake_k32()
        drives = _list_windows_drives()

    assert {d.letter for d in drives} == {"C:", "D:", "F:"}
    assert [d.mount_point for d in drives] == ["C:\\", "D:\\", "F:\\"]
    assert mock_load.return_value.GetLogicalDriveStringsW.call_count == 1
    assert mock_info.call_count == 3


def test_list_windows_drives_reallocates_when_buffer_too_small():
    """If the first buffer is too small (result_len >= buf_len), re-allocate
    with the reported length and call GetLogicalDriveStringsW again."""
    with mock.patch("radar_core.drive_identity._load_kernel32") as mock_load, \
            mock.patch("radar_core.drive_identity._windows_volume_info",
                       side_effect=_fake_volume_info):
        mock_load.return_value = _fake_k32(first_call_len=512)
        drives = _list_windows_drives()

    assert {d.letter for d in drives} == {"C:", "D:", "F:"}
    assert mock_load.return_value.GetLogicalDriveStringsW.call_count == 2
