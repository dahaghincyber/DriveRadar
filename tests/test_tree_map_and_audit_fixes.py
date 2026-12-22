# -*- coding: utf-8 -*-
"""Regression tests for tree map auto-persistence, >32k SQLite variable limit,
startup stale scan_state recovery, subfolder scan paths, and per-drive resume."""

import io
import json
import threading
import time
from pathlib import Path

import pytest

import DriveRadar
from conftest import make_drive, write_file
from radar_core.radar_engine import IndexedFile, RadarEngine, compute_quick_hash


def _make_handler(ctrl, path="/api/status", method="GET", body=b"{}"):
    Handler = DriveRadar.make_handler(ctrl)
    h = Handler.__new__(Handler)
    h.rfile = io.BytesIO(body)
    h.wfile = io.BytesIO()
    h.headers = {"Content-Length": str(len(body))}
    h.path = path
    h.command = method
    h.requestline = f"{method} {path} HTTP/1.1"
    h.request_version = "HTTP/1.1"
    h.close_connection = True
    h.protocol_version = "HTTP/1.1"
    h.log_message = lambda *args: None
    return h


def _read_body(handler):
    raw = handler.wfile.getvalue()
    _, _, body = raw.partition(b"\r\n\r\n")
    return json.loads(body)


def test_index_drive_writes_tree_map_immediately_even_when_paused_or_cancelled(tmp_path, monkeypatch):
    """Tree map .txt file is written right after folder mapping, before hashing finishes."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive = make_drive(tmp_path, "DriveMapNow", "MN000001", "Media Vault")
    root = Path(drive.mount_point)
    for i in range(6):
        write_file(root, f"Project_1403_01_10/clip_{i}.mp4", b"video-" * 50)

    pause_event = threading.Event()
    real_quick = compute_quick_hash
    map_existed_during_hash = []

    def check_map_mid_hash(path, **kw):
        maps_dir = app_dir / "maps"
        existing = list(maps_dir.glob("Map_*_MN00-0001.txt"))
        map_existed_during_hash.append(len(existing) == 1)
        pause_event.set()
        return real_quick(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", check_map_mid_hash)
    res = engine.index_drive(str(root), calendar="shamsi", drive_info=drive, pause_event=pause_event)

    assert res["paused"] is True
    assert any(map_existed_during_hash), "Map .txt must already exist in maps/ during file hashing"
    map_file = app_dir / "maps" / "Map_Media_Vault_MN00-0001.txt"
    assert map_file.is_file()
    assert "Project_1403_01_10" in map_file.read_text(encoding="utf-8-sig")


def test_large_drive_over_32766_files_prunes_without_sqlite_variable_limit_error(tmp_path):
    """Drives exceeding SQLite's 32,766 SQL variable limit complete cleanly without crashing."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive = make_drive(tmp_path, "HugeDrive", "HG000001", "Huge Archive")
    root = Path(drive.mount_point)

    # Seed SQLite with 35,000 existing rows (> 32,766 SQLITE_MAX_VARIABLE_NUMBER)
    # and verify index_drive prunes stale rows and reaches scan_state == 'complete'.
    seeded = [
        IndexedFile(
            volume_serial="HG000001",
            rel_path=f"OldBatch/file_{i:05d}.mp4",
            full_path=str(root / "OldBatch" / f"file_{i:05d}.mp4"),
            name=f"file_{i:05d}.mp4",
            ext=".mp4",
            size=128,
            mtime=100.0,
            quick_hash="qh",
        )
        for i in range(35_000)
    ]
    engine.catalog.replace_drive_index(
        {
            "volume_serial": "HG000001",
            "label": "Huge Archive",
            "mount_point": str(root),
            "root_path": str(root),
            "file_count": len(seeded),
            "total_indexed_bytes": 128 * len(seeded),
        },
        seeded,
        [],
    )

    # Create >33,000 lightweight files on disk? No — to test >32,766 *on_disk_rel*
    # directly without slow filesystem creation of 33k files, monkeypatch mapper.scan_tree!
    from radar_core import mapper

    root_node = mapper.TreeNode(
        name="HugeRoot",
        full_path=str(root),
        size=34_000 * 64,
        file_count=34_000,
        children=[mapper.TreeNode(name="Rush", full_path=str(root / "Rush"), size=34_000 * 64, file_count=34_000)],
    )
    fake_scanned_files = [
        mapper.ScannedFile(
            path=str(root / "Rush" / f"clip_{i:05d}.mp4"),
            rel_path=f"Rush/clip_{i:05d}.mp4",
            name=f"clip_{i:05d}.mp4",
            ext=".mp4",
            size=64,
            mtime=200.0,
        )
        for i in range(34_000)
    ]
    # Pre-seed matching quick hashes so resume=True skips disk open on fake files.
    matching_cached = [
        IndexedFile(
            volume_serial="HG000001",
            rel_path=f"Rush/clip_{i:05d}.mp4",
            full_path=str(root / "Rush" / f"clip_{i:05d}.mp4"),
            name=f"clip_{i:05d}.mp4",
            ext=".mp4",
            size=64,
            mtime=200.0,
            quick_hash="cached_qh",
        )
        for i in range(34_000)
    ]
    engine.catalog.upsert_files_checkpoint(
        {"volume_serial": "HG000001", "label": "Huge Archive", "scan_state": "in_progress"},
        matching_cached,
    )

    orig_scan_tree = mapper.scan_tree
    try:
        mapper.scan_tree = lambda *a, **kw: mapper.TreeScanResult(
            root=root_node, files=fake_scanned_files, dir_count=2, file_count=34_000
        )
        res = engine.index_drive(str(root), calendar="shamsi", drive_info=drive, resume=True)
    finally:
        mapper.scan_tree = orig_scan_tree

    assert res["cancelled"] is False
    assert res["file_count"] == 34_000
    drive_row = engine.catalog.get_drive("HG000001")
    assert drive_row["scan_state"] == "complete"
    # Stale 35,000 OldBatch rows pruned cleanly, leaving exact 34,000 on-disk rows.
    assert len(engine.catalog.get_files("HG000001")) == 34_000
    assert (app_dir / "maps" / "Map_Huge_Archive_HG00-0001.txt").is_file()


def test_startup_heals_stale_in_progress_drives_and_syncs_missing_maps(tmp_path):
    """Startup heals 100%-done 'in_progress' drives to 'complete', partial ones to 'incomplete',
    and recreates any missing .txt files in maps/ automatically."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))

    # Drive 1: 100% done in checkpoint_json, left stuck at 'in_progress' by old bug.
    engine.catalog.upsert_files_checkpoint(
        {
            "volume_serial": "AA100100",
            "label": "Finished Drive",
            "scan_state": "in_progress",
            "checkpoint_json": {"done": 50000, "total": 50000, "percent": 100.0},
            "tree_map": "└── [1403/01/01] (10.00 GB) Rush",
        },
        [],
    )
    # Drive 2: interrupted at 5.7%, left at 'in_progress'.
    engine.catalog.upsert_files_checkpoint(
        {
            "volume_serial": "BB005000",
            "label": "Partial Drive",
            "scan_state": "in_progress",
            "checkpoint_json": {"done": 570, "total": 10000, "percent": 5.7},
            "tree_map": "└── [1403/01/01] (2.00 GB) Projects",
        },
        [],
    )

    # Ensure maps dir has no files prior to AppController startup.
    maps_dir = app_dir / "maps"
    if maps_dir.exists():
        for f in maps_dir.glob("*.txt"):
            f.unlink()

    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    assert ctrl.catalog.get_drive("AA100100")["scan_state"] == "complete"
    assert ctrl.catalog.get_drive("BB005000")["scan_state"] == "incomplete"

    assert (maps_dir / "Map_Finished_Drive_AA10-0100.txt").is_file()
    assert (maps_dir / "Map_Partial_Drive_BB00-5000.txt").is_file()

    # Renaming a drive updates its map filename and removes the old duplicate.
    h = _make_handler(
        ctrl,
        "/api/fleet/register",
        "POST",
        json.dumps({"display_name": "Renamed Vault", "volume_serial": "AA100100"}).encode(),
    )
    h.do_POST()
    assert _read_body(h)["ok"] is True
    assert (maps_dir / "Map_Renamed_Vault_AA10-0100.txt").is_file()
    assert not (maps_dir / "Map_Finished_Drive_AA10-0100.txt").exists()


def test_calendar_change_updates_existing_map_files(tmp_path):
    """Switching calendar in settings re-renders saved .txt tree maps to the new calendar."""
    from datetime import datetime

    app_dir = tmp_path / "app"
    drive = make_drive(tmp_path, "CalDrive", "CA000001", "Cal Drive")
    root = Path(drive.mount_point)
    write_file(root, "Project_2024_03_20/clip.mp4", b"data" * 50, datetime(2024, 3, 20, 12, 0, 0))

    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    ctrl.engine.index_drive(str(root), calendar="shamsi", drive_info=drive)
    map_path = app_dir / "maps" / "Map_Cal_Drive_CA00-0001.txt"
    assert map_path.is_file()
    assert "1403/01/01" in map_path.read_text(encoding="utf-8-sig")

    ctrl.update_settings({"calendar": "gregorian"})
    assert "2024/03/20" in map_path.read_text(encoding="utf-8-sig")


def test_subfolder_scan_path_preserved_and_busy_analyze_keeps_current_job(tmp_path, monkeypatch):
    """_resolve_drive preserves explicit subfolder path; start_analyze while busy never overwrites current_job."""
    app_dir = tmp_path / "app"
    drive = make_drive(tmp_path, "SubDrive", "SB000001", "Sub Drive")
    sub = Path(drive.mount_point) / "SpecificProject"
    write_file(sub, "edit.mp4", b"abc" * 50)

    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive])
    monkeypatch.setattr(DriveRadar.drive_identity, "get_volume_info", lambda p: drive)

    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    _, resolved_path, resolved_serial = ctrl._resolve_drive("SB000001", str(sub))
    assert resolved_serial == "SB000001"
    assert Path(resolved_path) == sub

    # Simulate an active scan and confirm failing start_analyze() does not clobber current_job.
    with ctrl.lock:
        ctrl.busy = True
        ctrl.current_job = {"job_type": "scan", "volume_serial": "SB000001", "display_name": "Sub Drive"}
    try:
        with pytest.raises(RuntimeError):
            ctrl.start_analyze()
        assert ctrl.current_job["job_type"] == "scan"
        assert ctrl.current_job["volume_serial"] == "SB000001"
    finally:
        with ctrl.lock:
            ctrl.busy = False
            ctrl.current_job = {}
