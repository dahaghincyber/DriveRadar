# -*- coding: utf-8 -*-
"""Tests for per-drive SHA-256 control (v3.2.1)."""

import io
import json
import threading
import time
from pathlib import Path

import DriveRadar
from conftest import make_drive, write_file
from radar_core.radar_engine import (
    RadarEngine,
    compute_full_sha256,
    compute_quick_hash,
)


def _wait_for(cond, deadline_sec=10.0, interval=0.05):
    deadline = time.time() + deadline_sec
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(interval)
    return cond()


# ---------------- engine-level: cancel SHA-256 marks skip_auto_sha ------------

def test_cancel_sha_marks_skip_auto_sha_and_spares_drive(tmp_path, monkeypatch):
    """Cancelling SHA-256 opts out affected drives; a later fleet re-scan spares
    the cancelled drive (no re-hash) while keeping its tree map intact."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    content = b"shared-content-" * 300
    write_file(a, "clip.mp4", content)
    write_file(b, "clip.mp4", content)
    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)

    # Cancel right as the first file is being hashed: compute_full_sha256 is
    # entered once, then honours cancel_event and returns None.
    cancel_event = threading.Event()
    sha_calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        sha_calls.append(path)
        if len(sha_calls) == 1:
            cancel_event.set()  # interrupt mid-hash of the first file
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)
    findings = engine.analyze_fleet(online_drives=[drive_a, drive_b], cancel_event=cancel_event)
    assert len(sha_calls) == 1  # compute_full_sha256 entered once, then cancelled
    # Affected drives are opted out of future auto SHA-256 verification.
    assert engine.catalog.get_drive("AA000001")["skip_auto_sha"] == 1
    assert engine.catalog.get_drive("BB000002")["skip_auto_sha"] == 1
    # Tree maps preserved for the AI Brief (cancel must not wipe them).
    tm_a = engine.catalog.get_tree_map("AA000001")
    tm_b = engine.catalog.get_tree_map("BB000002")

    # Re-run fleet analysis (as if scanning / refreshing): opted-out drives are
    # NOT re-verified; no drive gets re-hashed.
    sha_calls2 = []
    real_sha2 = compute_full_sha256

    def counting_sha2(path, **kw):
        sha_calls2.append(path)
        return real_sha2(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha2)
    findings2 = engine.analyze_fleet(online_drives=[drive_a, drive_b])
    assert len(sha_calls2) == 0, f"opted-out drives must not be re-hashed: {sha_calls2}"
    assert engine.catalog.get_drive("AA000001")["skip_auto_sha"] == 1
    assert engine.catalog.get_tree_map("AA000001") == tm_a


# ---------------- API-level helpers ------------------------------------------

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


def _install_drive_mocks(monkeypatch, drives):
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: list(drives.values()))
    monkeypatch.setattr(
        DriveRadar.drive_identity, "get_volume_info",
        lambda p: drives.get(p)
        or DriveRadar.drive_identity.DriveInfo(
            volume_serial="UNKNOWN", label="X", mount_point=p, total_bytes=1000,
            free_bytes=500, filesystem="NTFS", drive_type="removable", is_online=True,
        ),
    )
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)


def test_api_verify_sha_resets_skip_and_verifies_only_target(tmp_path, monkeypatch):
    """POST /api/verify-sha/start resets skip_auto_sha=0 and verifies only that
    drive (targeted, no folder re-walk) when not busy."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    q_path = str(tmp_path / "Q")
    Path(q_path).mkdir(parents=True, exist_ok=True)
    Path(q_path, "q1.bin").write_bytes(b"q-data-" * 100)
    Path(q_path, "q2.bin").write_bytes(b"q-data-" * 100)

    drives = {
        q_path: DriveRadar.drive_identity.DriveInfo(
            volume_serial="Q001", label="Q Drive", mount_point=q_path,
            total_bytes=1000, free_bytes=500, filesystem="NTFS",
            drive_type="removable", is_online=True,
        ),
    }
    _install_drive_mocks(monkeypatch, drives)

    # Index Q without computing full SHA (index_drive default compute_full=False),
    # so Q has unverified duplicate candidates.
    drive_q = make_drive(tmp_path, "DriveQ", "Q001", "Q Drive")
    ctrl.engine.index_drive(q_path, calendar="gregorian", drive_info=drive_q)
    ctrl.catalog.set_drive_skip_auto_sha("Q001", True)
    assert ctrl.catalog.get_drive("Q001")["skip_auto_sha"] == 1

    sha_calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        sha_calls.append(path)
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)

    h = _make_handler(ctrl, "/api/verify-sha/start", "POST",
                      json.dumps({"volume_serial": "Q001"}).encode())
    h.do_POST()
    body = _read_body(h)
    assert body["queued"] is False
    assert body["volume_serial"] == "Q001"
    # skip_auto_sha reset back to 0 (opted back in).
    assert _wait_for(lambda: ctrl.catalog.get_drive("Q001")["skip_auto_sha"] == 0)
    # Q's two duplicate files verified exactly once (targeted, no re-walk of folders).
    assert _wait_for(lambda: all(f.full_sha256 for f in ctrl.catalog.get_files("Q001")))
    q_calls = [c for c in sha_calls if Path(c).parent == Path(q_path)]
    assert len(q_calls) == 2, f"Q's two dups verified once each: {q_calls}"


def test_api_verify_sha_queues_when_busy_and_runs_after(tmp_path, monkeypatch):
    """POST /api/verify-sha/start enqueues when another scan is busy, then runs
    in turn and resets skip_auto_sha=0."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    q_path = str(tmp_path / "Q")
    r_path = str(tmp_path / "R")
    Path(q_path).mkdir(parents=True, exist_ok=True)
    Path(r_path).mkdir(parents=True, exist_ok=True)
    Path(q_path, "q1.bin").write_bytes(b"q-data-" * 100)
    Path(q_path, "q2.bin").write_bytes(b"q-data-" * 100)
    Path(r_path, "r.bin").write_bytes(b"r-data-" * 100)

    drives = {
        q_path: DriveRadar.drive_identity.DriveInfo(
            volume_serial="Q001", label="Q Drive", mount_point=q_path,
            total_bytes=1000, free_bytes=500, filesystem="NTFS",
            drive_type="removable", is_online=True,
        ),
        r_path: DriveRadar.drive_identity.DriveInfo(
            volume_serial="R002", label="R Drive", mount_point=r_path,
            total_bytes=1000, free_bytes=500, filesystem="NTFS",
            drive_type="removable", is_online=True,
        ),
    }
    _install_drive_mocks(monkeypatch, drives)
    drive_q = make_drive(tmp_path, "DriveQ", "Q001", "Q Drive")
    ctrl.engine.index_drive(q_path, calendar="gregorian", drive_info=drive_q)
    ctrl.catalog.set_drive_skip_auto_sha("Q001", True)

    sha_calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        sha_calls.append(path)
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)

    # Start a busy scan on R (slow quick hash keeps it in-flight).
    _slow = None

    def slow_quick(path, **kw):
        time.sleep(0.05)
        return compute_quick_hash(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", slow_quick)

    ctrl.start_scan(volume_serial="R002", path=r_path)
    assert ctrl.busy is True

    h = _make_handler(ctrl, "/api/verify-sha/start", "POST",
                      json.dumps({"volume_serial": "Q001"}).encode())
    h.do_POST()
    body = _read_body(h)
    assert body["queued"] is True
    assert any(q.get("task_type") == "verify_sha" for q in ctrl.scan_queue)

    # R finishes, then the queued verify_sha runs: skip_auto_sha reset to 0,
    # Q's duplicates verified exactly once.
    assert _wait_for(lambda: ctrl.busy is False and len(ctrl.scan_queue) == 0, deadline_sec=30)
    assert ctrl.catalog.get_drive("Q001")["skip_auto_sha"] == 0
    q_calls = [c for c in sha_calls if Path(c).parent == Path(q_path)]
    assert len(q_calls) == 2, f"Q's two dups verified once each: {q_calls}"
    q_files = ctrl.catalog.get_files("Q001")
    assert all(f.full_sha256 for f in q_files)
