# -*- coding: utf-8 -*-
"""Tests for persistent storage, exported tree maps and startup findings restore."""
import io
import json
import os
import time
from pathlib import Path

import DriveRadar
from conftest import make_drive, write_file


def _make_handler(ctrl, path):
    Handler = DriveRadar.make_handler(ctrl)
    h = Handler.__new__(Handler)
    h.rfile = io.BytesIO(b"")
    h.wfile = io.BytesIO()
    h.headers = {}
    h.path = path
    h.command = "GET"
    h.requestline = f"GET {path} HTTP/1.1"
    h.request_version = "HTTP/1.1"
    h.close_connection = True
    h.protocol_version = "HTTP/1.1"
    h.log_message = lambda *args: None
    return h


def test_get_app_dir_uses_localappdata_default(tmp_path, monkeypatch):
    local = tmp_path / "local"
    home = tmp_path / "home"
    monkeypatch.delenv("DRIVERADAR_DATA_DIR", raising=False)
    monkeypatch.setattr(DriveRadar, "_code_dir", lambda: str(tmp_path / "code"))
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(local))
        expected = local / "DriveRadar"
    else:
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setattr(DriveRadar.os.path, "expanduser", lambda p: str(home))
        expected = home / ".driveradar"
    app_dir = DriveRadar.get_app_dir()
    assert app_dir == str(expected)
    assert Path(app_dir).is_dir()


def test_get_app_dir_migrates_legacy_catalog(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    legacy_db = code_dir / "driveradar_catalog.db"
    legacy_db.write_bytes(b"legacy-catalog-bytes")

    monkeypatch.setenv("DRIVERADAR_DATA_DIR", str(data_dir))
    monkeypatch.setattr(DriveRadar, "_code_dir", lambda: str(code_dir))

    app_dir = DriveRadar.get_app_dir()
    assert app_dir == str(data_dir)
    migrated = Path(app_dir) / "driveradar_catalog.db"
    assert migrated.is_file()
    assert migrated.read_bytes() == b"legacy-catalog-bytes"


def test_reopen_restores_drives_and_findings(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DRIVERADAR_DATA_DIR", str(data_dir))
    monkeypatch.setattr(DriveRadar, "_code_dir", lambda: str(tmp_path / "code"))
    drive = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    root = Path(drive.mount_point)
    content = b"clip-data-" * 500
    write_file(root, "Rush/clip.mp4", content)
    write_file(root, "Old/clip.mp4", content)
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive])

    first = DriveRadar.AppController()
    assert first.app_dir == str(data_dir)
    assert Path(first.maps_dir).is_dir()
    first.engine.index_drive(str(root), calendar="shamsi", drive_info=drive)
    first.orchestrator.record_scan(
        "AA000001",
        display_name="Archive A",
        label=drive.label,
        total_bytes=drive.total_bytes,
        free_bytes=drive.free_bytes,
        file_count=2,
        total_indexed_bytes=len(content) * 2,
    )
    assert len(first.catalog.list_drives()) == 1

    reopened = DriveRadar.AppController()
    drives = reopened.catalog.list_drives()
    assert [d["volume_serial"] for d in drives] == ["AA000001"]
    assert reopened.findings is not None
    assert reopened.findings.file_count == 2
    assert reopened.findings.to_dict()["stats"]["drive_count"] == 1
    assert reopened.findings.to_dict()["stats"]["file_count"] == 2


def test_scan_autosaves_tree_map_and_drive_map_endpoint_returns_path(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DRIVERADAR_DATA_DIR", str(data_dir))
    monkeypatch.setattr(DriveRadar, "_code_dir", lambda: str(tmp_path / "code"))
    drive = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    root = Path(drive.mount_point)
    write_file(root, "Rush/clip.mp4", b"clip-data-" * 400)
    write_file(root, "پروژه/فیلم.mp4", b"persian-folder-" * 300)
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive])

    ctrl = DriveRadar.AppController()
    ctrl.start_scan(volume_serial="AA000001")
    deadline = time.time() + 20.0
    while ctrl.busy and time.time() < deadline:
        time.sleep(0.02)
    assert not ctrl.busy, "scan did not finish in time"
    assert ctrl.last_error == ""

    maps_dir = Path(data_dir) / "maps"
    map_files = list(maps_dir.glob("Map_*.txt"))
    assert len(map_files) == 1
    assert map_files[0].name == "Map_Archive_A_AA00-0001.txt"

    raw = map_files[0].read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "tree map must be saved as utf-8-sig"
    saved_text = raw.decode("utf-8-sig")
    assert saved_text.strip()
    assert saved_text == ctrl.engine.render_drive_map("AA000001", calendar="shamsi")

    map_files[0].unlink()
    handler = _make_handler(ctrl, "/api/drive-map?serial=AA000001&calendar=shamsi")
    handler.do_GET()
    response_raw = handler.wfile.getvalue()
    body = response_raw.split(b"\r\n\r\n", 1)[-1]
    payload = json.loads(body.decode("utf-8"))
    assert payload["tree_map"].strip()
    assert payload["file_path"]
    assert Path(payload["file_path"]).is_file()
    assert Path(payload["file_path"]).parent == maps_dir
    assert Path(payload["file_path"]).name == "Map_Archive_A_AA00-0001.txt"
