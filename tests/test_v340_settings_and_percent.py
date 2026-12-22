# -*- coding: utf-8 -*-
"""Tests for v3.4.0 configurable font_size_px setting and paused percent sync."""

import io
import json
import threading
import time
from pathlib import Path

import pytest

import DriveRadar
from conftest import make_drive, write_file
from radar_core.radar_engine import compute_quick_hash


def _make_handler(ctrl, path="/api/settings", method="GET", body=b"{}"):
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


def _wait_for(cond, deadline_sec=10.0, interval=0.05):
    deadline = time.time() + deadline_sec
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(interval)
    return cond()


def test_settings_font_size_default_and_persistence(tmp_path):
    """font_size_px defaults to 14.0, updates via /api/settings, and persists in SQLite."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))

    h_get = _make_handler(ctrl, "/api/settings", "GET")
    h_get.do_GET()
    body = _read_body(h_get)
    assert body["font_size_px"] == 14.0
    assert body["version"] == DriveRadar.APP_VERSION

    for size in (13, 15.5, 17, 12, 18):
        h_post = _make_handler(
            ctrl, "/api/settings", "POST", json.dumps({"font_size_px": size}).encode()
        )
        h_post.do_POST()
        updated = _read_body(h_post)
        assert updated["font_size_px"] == float(size)

    # Re-instantiate controller against same app_dir to confirm SQLite persistence.
    ctrl2 = DriveRadar.AppController(app_dir=str(app_dir))
    assert ctrl2.get_settings()["font_size_px"] == 18.0


@pytest.mark.parametrize("bad_value", [11.9, 10, 18.1, 24, 0, -5, "huge", None])
def test_settings_font_size_validation_rejects_out_of_range(tmp_path, bad_value):
    """POST /api/settings rejects font_size_px values outside 12..18 or non-numeric."""
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    h_post = _make_handler(
        ctrl, "/api/settings", "POST", json.dumps({"font_size_px": bad_value}).encode()
    )
    h_post.do_POST()
    body = _read_body(h_post)
    assert "error" in body
    assert ctrl.get_settings()["font_size_px"] == 14.0


def test_paused_job_percent_matches_checkpoint_percent(tmp_path, monkeypatch):
    """paused_job.percent and drive.paused_pct stay synced to checkpoint_json.percent."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    drive = make_drive(tmp_path, "SyncDrive", "SY000001", "Sync Drive")
    root = Path(drive.mount_point)
    for i in range(25):
        write_file(root, f"clip_{i:02d}.bin", b"payload-%d-" % i * 100)

    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive])
    monkeypatch.setattr(DriveRadar.drive_identity, "get_volume_info", lambda p: drive)
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)

    real_quick = compute_quick_hash
    live_percents = []

    def slow_quick(path, **kw):
        time.sleep(0.03)
        return real_quick(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", slow_quick)

    orig_set_progress = ctrl.set_progress

    def capture_progress(stage, pct, detail=""):
        if "Indexing files" in stage:
            live_percents.append(pct)
        orig_set_progress(stage, pct, detail)

    monkeypatch.setattr(ctrl, "set_progress", capture_progress)

    ctrl.start_scan(volume_serial="SY000001", path=str(root))
    assert _wait_for(lambda: len(live_percents) >= 1)
    # First progress report for 1/25 files must be 4.0% (not 10 + 80 * 1/25 = 13.2%).
    assert live_percents[0] == pytest.approx(4.0, abs=0.1)

    ctrl.pause()
    assert _wait_for(lambda: (ctrl.catalog.get_drive("SY000001") or {}).get("scan_state") == "paused")

    drive_row = ctrl.catalog.get_drive("SY000001")
    cp = json.loads(drive_row["checkpoint_json"])
    status = ctrl.get_status()
    drives_payload = ctrl.build_drives_payload([drive])
    card = next(d for d in drives_payload["drives"] if d["volume_serial"] == "SY000001")

    assert status["paused_job"]["percent"] == pytest.approx(cp["percent"], abs=0.05)
    assert card["paused_pct"] == pytest.approx(cp["percent"], abs=0.05)
    assert status["paused_job"]["percent"] == pytest.approx(card["paused_pct"], abs=0.05)

    # Simulate a legacy mismatched paused_job record stored in SQLite (e.g. 10.5% vs 0.8%).
    ctrl._persist_paused_job({
        "job_type": "scan",
        "volume_serial": "SY000001",
        "display_name": "Sync Drive",
        "percent": 10.5,
    })
    synced_status = ctrl.get_status()
    assert synced_status["paused_job"]["percent"] == pytest.approx(cp["percent"], abs=0.05)
