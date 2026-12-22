# -*- coding: utf-8 -*-
"""Tests for checkpointed pause & cross-reboot resume (v3.2.0)."""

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


# -- engine-level checkpoint/pause/resume -------------------------------------

def test_index_drive_checkpoint_pause_saves_progress(tmp_path, monkeypatch):
    """Pausing mid-scan checkpoints already-indexed files (scan_state == 'paused')."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    serial = "CP000001"
    drive = make_drive(tmp_path, "DriveCP", serial, "Checkpoint Drive")
    root = Path(drive.mount_point)
    for i in range(12):
        write_file(root, f"file_{i:02d}.bin", b"content-%d-" % i * 400)

    pause_event = threading.Event()
    calls = []
    real_quick = compute_quick_hash

    def counting_quick(path, **kw):
        calls.append(path)
        if len(calls) == 5:
            pause_event.set()
        return real_quick(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", counting_quick)

    res = engine.index_drive(str(root), calendar="gregorian", drive_info=drive, pause_event=pause_event)
    assert res["paused"] is True
    assert res["cancelled"] is False
    assert res["total_files"] == 12
    assert 0 < res["completed_files"] <= 12
    assert res["scan_state"] == "paused"
    assert res["percent"] > 0

    drive_row = engine.catalog.get_drive(serial)
    assert drive_row["scan_state"] == "paused"
    cj = json.loads(drive_row["checkpoint_json"] or "{}")
    assert cj["done"] == res["completed_files"]
    assert cj["total"] == 12

    indexed = engine.catalog.get_files(serial)
    assert len(indexed) == res["completed_files"]
    assert all(f.quick_hash for f in indexed)


def test_index_drive_resume_reuses_cached_quick_hashes(tmp_path, monkeypatch):
    """Resuming after re-instantiating RadarEngine reuses cached quick hashes."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    serial = "CR000001"
    drive = make_drive(tmp_path, "DriveCR", serial, "Resume Drive")
    root = Path(drive.mount_point)
    for i in range(12):
        write_file(root, f"file_{i:02d}.bin", b"content-%d-" % i * 400)

    pause_event = threading.Event()
    calls = []
    real_quick = compute_quick_hash

    def counting_quick(path, **kw):
        calls.append(path)
        if len(calls) == 5:
            pause_event.set()
        return real_quick(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", counting_quick)
    res = engine.index_drive(str(root), calendar="gregorian", drive_info=drive, pause_event=pause_event)
    assert res["paused"] is True
    done_before = res["completed_files"]

    # New engine instance against the same data dir (simulates app restart / reboot).
    engine2 = RadarEngine(str(app_dir))
    resumed_calls = []
    real_quick2 = compute_quick_hash

    def counting_quick2(path, **kw):
        resumed_calls.append(path)
        return real_quick2(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", counting_quick2)
    res2 = engine2.index_drive(str(root), calendar="gregorian", drive_info=drive, resume=True)
    assert res2["paused"] is False
    assert res2["cancelled"] is False
    assert res2["file_count"] == 12
    # Cached files were not re-read from disk.
    assert len(resumed_calls) == 12 - done_before, resumed_calls
    assert set(resumed_calls).isdisjoint(set(calls[:done_before]))

    drive_row = engine2.catalog.get_drive(serial)
    assert drive_row["scan_state"] == "complete"
    assert len(engine2.catalog.get_files(serial)) == 12


def test_index_drive_resume_reuses_cached_full_sha256(tmp_path, monkeypatch):
    """Resume reuses cached full SHA-256 for unchanged files without re-hashing."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    serial = "CF000001"
    drive = make_drive(tmp_path, "DriveCF", serial, "Full Hash Drive")
    root = Path(drive.mount_point)
    content = b"keep-this-hash-" * 100
    write_file(root, "keep.bin", content)
    write_file(root, "change.bin", b"other-content-" * 100)

    engine.index_drive(str(root), calendar="gregorian", drive_info=drive, compute_full=True)
    before = {f.rel_path: f.full_sha256 for f in engine.catalog.get_files(serial)}
    assert before["keep.bin"]
    assert before["change.bin"]

    # Re-scan with resume: quick hash matches, mtime unchanged -> full SHA reused.
    sha_calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        sha_calls.append(path)
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)
    res = engine.index_drive(str(root), calendar="gregorian", drive_info=drive, resume=True, compute_full=True)
    assert res["paused"] is False
    # No full SHA-256 recompute for cached, unchanged files.
    assert sha_calls == [], f"full SHA-256 must not be recomputed for cached files: {sha_calls}"
    after = {f.rel_path: f.full_sha256 for f in engine.catalog.get_files(serial)}
    assert after == before


def test_analyze_fleet_pause_preserves_verified_hashes(tmp_path, monkeypatch):
    """Pausing analyze_fleet mid SHA-256 keeps verified hashes and returns partial findings."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    content = b"shared-content-" * 300
    write_file(a, "Rush/clip.mp4", content)
    write_file(b, "Copied_/clip.mp4", content)
    write_file(b, "Collect/clip.mp4", content)
    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)

    pause_event = threading.Event()
    sha_calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        sha_calls.append(path)
        if len(sha_calls) == 2:
            pause_event.set()
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)
    findings = engine.analyze_fleet(online_drives=[drive_a, drive_b], pause_event=pause_event)
    assert findings.is_paused is True
    assert findings.verified_candidates == 2
    assert findings.total_candidates == 3

    # Exactly two full SHA-256 verifications ran and were persisted.
    assert len(sha_calls) == 2
    by_path = {f.rel_path: f for f in engine.catalog.get_files()}
    verified = [p for p, f in by_path.items() if f.full_sha256]
    assert len(verified) == 2
    assert set(verified) <= {"Rush/clip.mp4", "Copied_/clip.mp4", "Collect/clip.mp4"}

    # Partial findings still surface the cluster formed by verified hashes.
    assert len(findings.clusters) == 1
    assert findings.clusters[0].verified is True

    # Resume with a fresh engine against the same catalog: skip verified, hash the rest.
    engine2 = RadarEngine(str(app_dir))
    sha_calls2 = []

    def counting_sha2(path, **kw):
        sha_calls2.append(path)
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha2)
    findings2 = engine2.analyze_fleet(online_drives=[drive_a, drive_b])
    assert findings2.is_paused is False
    assert len(sha_calls2) == 1, f"must only hash the remaining candidate: {sha_calls2}"
    assert Path(sha_calls2[0]).name == "clip.mp4"
    all_rows = {f.rel_path: f for f in engine2.catalog.get_files()}
    assert all(f.full_sha256 for f in all_rows.values())
    assert len(findings2.clusters) == 1
    assert findings2.clusters[0].verified is True


# -- API-level pause / resume / discard --------------------------------------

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


def _online_drives(tmp_path):
    """Two drives whose mount points are real temp dirs (so scans find files)."""
    q_path = str(tmp_path / "Q")
    r_path = str(tmp_path / "R")
    Path(q_path).mkdir(parents=True, exist_ok=True)
    Path(r_path).mkdir(parents=True, exist_ok=True)
    return {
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


def _slow_quick_hash(monkeypatch, delay_sec=0.2):
    """Slow quick hash so a scan stays in-flight long enough to pause deterministically."""
    real_quick = compute_quick_hash

    def slow_quick(path, **kw):
        time.sleep(delay_sec)
        return real_quick(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_quick_hash", slow_quick)


def test_api_pause_resume_round_trip_keeps_queue_and_drains(tmp_path, monkeypatch):
    """POST /api/pause + /api/resume: queue preserved, queued drive drained, paused drive resumed."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    drives = _online_drives(tmp_path)
    _install_drive_mocks(monkeypatch, drives)
    q_path = str(tmp_path / "Q")
    r_path = str(tmp_path / "R")
    Path(q_path).mkdir(parents=True, exist_ok=True)
    Path(r_path).mkdir(parents=True, exist_ok=True)
    for i in range(20):
        Path(q_path, f"q{i:02d}.bin").write_bytes(b"q-data-" * 100)
    Path(r_path, "r.bin").write_bytes(b"r-data-" * 100)

    _slow_quick_hash(monkeypatch, delay_sec=0.05)

    r1 = ctrl.start_scan(volume_serial="Q001", path=q_path)
    assert r1["queued"] is False
    assert ctrl.busy is True

    # Second scan while busy -> queued, order preserved.
    r2 = ctrl.start_scan(volume_serial="R002", path=r_path)
    assert r2["queued"] is True
    assert len(ctrl.scan_queue) == 1
    assert ctrl.scan_queue[0]["volume_serial"] == "R002"

    # Give the worker time to start and hash several files (mid-scan; more
    # files remain so the next pause check observes pause_event).
    time.sleep(0.3)

    # Pause the active scan mid-hash.
    h = _make_handler(ctrl, "/api/pause", "POST", b"{}")
    h.do_POST()
    assert _read_body(h)["paused"] is True
    assert ctrl._paused_job is not None
    assert ctrl._paused_job["job_type"] == "scan"
    assert ctrl._paused_job["volume_serial"] == "Q001"
    assert ctrl._paused_job["path"] == q_path
    # persisted in SQLite settings
    assert ctrl.catalog.get_setting("paused_job")
    # scan_queue intact at pause() time (pause() does not clear the queue).
    assert len(ctrl.scan_queue) == 1
    status = ctrl.get_status()
    assert status["has_resumable_work"] is True
    assert status["paused_job"]["volume_serial"] == "Q001"

    # Wait until the worker flushed scan_state='paused' for Q.
    assert _wait_for(lambda: ctrl.catalog.get_drive("Q001")["scan_state"] == "paused")
    # Pause keeps the queue intact: R is still queued, not yet started.
    assert len(ctrl.scan_queue) == 1
    assert ctrl.catalog.get_drive("R002") is None or ctrl.catalog.get_drive("R002")["scan_state"] != "complete"

    # Resume: paused job cleared, Q resumes from its checkpoint, then R is drained.
    h = _make_handler(ctrl, "/api/resume", "POST", b"{}")
    h.do_POST()
    body = _read_body(h)
    assert body["resumed"] is True
    assert ctrl._paused_job is None
    assert not ctrl.catalog.get_setting("paused_job")

    assert _wait_for(
        lambda: (ctrl.catalog.get_drive("Q001") or {}).get("scan_state") == "complete"
        and (ctrl.catalog.get_drive("R002") or {}).get("scan_state") == "complete"
        and not ctrl.busy,
        deadline_sec=30,
    )
    q_files = ctrl.catalog.get_files("Q001")
    r_files = ctrl.catalog.get_files("R002")
    assert len(q_files) == 20 and len(r_files) == 1
    assert ctrl.catalog.get_drive("Q001")["scan_state"] == "complete"
    assert ctrl.catalog.get_drive("R002")["scan_state"] == "complete"


def test_api_pause_discard_clears_paused_job_and_queue(tmp_path, monkeypatch):
    """POST /api/pause/discard clears paused_job, optionally the scan queue."""
    app_dir = tmp_path / "app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    drives = _online_drives(tmp_path)
    _install_drive_mocks(monkeypatch, drives)
    q_path = str(tmp_path / "Q")
    r_path = str(tmp_path / "R")
    Path(q_path).mkdir(parents=True, exist_ok=True)
    Path(r_path).mkdir(parents=True, exist_ok=True)
    for i in range(5):
        Path(q_path, f"q{i:02d}.bin").write_bytes(b"q-data-" * 100)
    Path(r_path, "r.bin").write_bytes(b"r-data-" * 100)

    _slow_quick_hash(monkeypatch, delay_sec=0.05)

    ctrl.start_scan(volume_serial="Q001", path=q_path)
    assert ctrl.busy is True
    ctrl.start_scan(volume_serial="R002", path=r_path)
    assert len(ctrl.scan_queue) == 1

    h = _make_handler(ctrl, "/api/pause", "POST", b"{}")
    h.do_POST()
    assert ctrl._paused_job is not None

    h = _make_handler(
        ctrl, "/api/pause/discard", "POST",
        json.dumps({"clear_queue": True}).encode(),
    )
    h.do_POST()
    body = _read_body(h)
    assert body["ok"] is True
    assert body["clear_queue"] is True
    assert body["discarded"] is True
    assert ctrl._paused_job is None
    assert not ctrl.catalog.get_setting("paused_job")
    assert ctrl.scan_queue == []
    assert _wait_for(lambda: not ctrl.busy, deadline_sec=10)
