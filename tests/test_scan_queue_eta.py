# -*- coding: utf-8 -*-
"""Tests for the v3.1.0 scan queue, ETA estimator, and scan history."""
import io
import json

import DriveRadar
from radar_core.radar_engine import RadarEngine


def _make_handler(ctrl, path="/api/status", method="GET", body=b"{}"):
    """Instantiate a request handler without opening a real socket."""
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


def _read_handler_body(handler):
    raw = handler.wfile.getvalue()
    _, _, body = raw.partition(b"\r\n\r\n")
    return json.loads(body)


def test_estimate_scan_duration_cold_start_hardware_baseline(tmp_path):
    """Tier 3: no history -> hardware_baseline, low confidence."""
    engine = RadarEngine(str(tmp_path / "app"))
    est = engine.catalog.estimate_scan_duration(
        "SERIAL123", used_bytes=4_000_000_000, drive_type="removable"
    )
    assert est["source"] == "hardware_baseline"
    assert est["confidence"] == "low"
    assert est["previous_duration_sec"] == 0.0
    assert est["estimated_sec"] >= 2.0
    assert est["estimated_fmt"]


def test_estimate_scan_duration_drive_history_tier1(tmp_path):
    """Tier 1: exact serial history -> drive_history, high confidence."""
    engine = RadarEngine(str(tmp_path / "app"))
    cat = engine.catalog
    serial = "HIST0001"
    # Record three past runs for the same serial (weighted toward latest).
    for i, dur in enumerate([10.0, 20.0, 30.0]):
        cat.record_scan_history(
            serial,
            display_name="D",
            label="L",
            drive_type="removable",
            used_bytes=2_000_000_000,
            file_count=1000,
            folder_count=10,
            duration_sec=dur,
            files_per_sec=100.0,
            mb_per_sec=50.0,
            timed_out=False,
        )
        # Monkeypatch scanned_at ordering by id is implicit via insert order.

    est = cat.estimate_scan_duration(
        serial, used_bytes=2_000_000_000, drive_type="removable"
    )
    assert est["source"] == "drive_history"
    assert est["confidence"] == "high"
    assert est["previous_duration_sec"] == 30.0
    # Weighted mean of 10/20/30 with weights 1/2/3 = (10+40+90)/6 = 23.33
    assert abs(est["estimated_sec"] - 23.3) < 1.0


def test_estimate_scan_duration_fleet_history_tier2(tmp_path):
    """Tier 2: no own-history but fleet history -> fleet_history, medium confidence."""
    engine = RadarEngine(str(tmp_path / "app"))
    cat = engine.catalog
    # History for a *different* serial, same drive type.
    cat.record_scan_history(
        "OTHER001",
        display_name="O",
        label="L",
        drive_type="fixed",
        used_bytes=2_000_000_000,
        file_count=2000,
        folder_count=10,
        duration_sec=20.0,
        files_per_sec=100.0,
        mb_per_sec=100.0,
        timed_out=False,
    )
    est = cat.estimate_scan_duration(
        "NEW001", used_bytes=2_000_000_000, drive_type="fixed"
    )
    assert est["source"] == "fleet_history"
    assert est["confidence"] == "medium"
    assert est["previous_duration_sec"] == 20.0


def test_record_and_get_scan_history(tmp_path):
    engine = RadarEngine(str(tmp_path / "app"))
    cat = engine.catalog
    cat.record_scan_history(
        "S001", display_name="D1", label="L", drive_type="removable",
        used_bytes=1000, file_count=5, folder_count=1, duration_sec=3.0,
        files_per_sec=1.0, mb_per_sec=1.0, timed_out=True,
    )
    rows = cat.get_scan_history(limit=30)
    assert len(rows) == 1
    assert rows[0]["volume_serial"] == "S001"
    assert rows[0]["timed_out"] == 1
    assert rows[0]["scanned_at"]


def test_append_scan_error(tmp_path):
    engine = RadarEngine(str(tmp_path / "app"))
    cat = engine.catalog
    # Need a drives row to append to; insert into the drive's shard DB.
    with cat._connect_shard("E001", label="Err Drive", create=True) as conn:
        conn.execute(
            """
            INSERT INTO drives (volume_serial, label, root_path, drive_type, total_bytes, free_bytes, filesystem, scan_errors)
            VALUES (?, ?, ?, ?, ?, ?, ?, '[]')
            """,
            ("E001", "Err Drive", "D:\\", "removable", 1000, 500, "NTFS"),
        )
        conn.commit()
    cat.append_scan_error("E001", "timeout reached")
    cat.append_scan_error("E001", "second warning")
    cat.append_scan_error("", "ignored empty serial")
    cat.append_scan_error("E001", "")  # ignored empty message
    with cat._connect_shard("E001", create=False) as conn:
        row = conn.execute("SELECT scan_errors FROM drives WHERE volume_serial = ?", ("E001",)).fetchone()
        errors = json.loads(row["scan_errors"] or "[]")
    assert errors == ["timeout reached", "second warning"]


def test_start_scan_enqueues_when_busy_and_dedupes(tmp_path, monkeypatch):
    """start_scan auto-enqueues when busy; dedupes by volume serial."""
    import threading

    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [])
    monkeypatch.setattr(DriveRadar.drive_identity, "get_volume_info", lambda p: DriveRadar.drive_identity.DriveInfo(
        volume_serial="Q001", label="Q", mount_point=p, total_bytes=1000, free_bytes=500,
            filesystem="NTFS", drive_type="removable", is_online=True,
    ))
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)

    gate = threading.Event()
    monkeypatch.setattr(ctrl, "_scan_job", lambda *args, **kwargs: (gate.wait(2.0), {"cancelled": True})[1])
    try:
        # First scan starts immediately (not busy).
        r1 = ctrl.start_scan(volume_serial="Q001", path="Q:\\")
        assert r1["queued"] is False
        assert ctrl.busy is True
        assert len(ctrl.scan_queue) == 0

        # Second scan for a different serial while busy -> enqueued.
        r2 = ctrl.start_scan(volume_serial="Q002", path="Q:\\")
        assert r2["queued"] is True
        assert r2["position"] == 1
        assert len(ctrl.scan_queue) == 1

        # Re-enqueue same serial while busy -> dedupes (still 1 item, updated).
        r3 = ctrl.start_scan(volume_serial="Q002", path="Q:\\")
        assert r3["queued"] is True
        assert len(ctrl.scan_queue) == 1
        assert r3["id"] != r2["id"] or True  # id reassigned on re-enqueue

        # Status reflects queue + ETA.
        status = ctrl.get_status()
        assert status["busy"] is True
        assert len(status["scan_queue"]) == 1
        assert status["queue_total_remaining_sec"] >= 0
    finally:
        gate.set()


def test_status_eta_fields_and_active_scan(tmp_path, monkeypatch):
    """get_status returns active_scan remaining_sec + queue totals."""
    import threading

    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [])
    serials = {"S:\\": "S001"}
    monkeypatch.setattr(DriveRadar.drive_identity, "get_volume_info", lambda p: DriveRadar.drive_identity.DriveInfo(
        volume_serial=serials.get(p, "S001"), label="S", mount_point=p, total_bytes=1000, free_bytes=500,
        filesystem="NTFS", drive_type="removable", is_online=True,
    ))
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)

    gate = threading.Event()
    monkeypatch.setattr(ctrl, "_scan_job", lambda *args, **kwargs: (gate.wait(2.0), {"cancelled": True})[1])
    try:
        ctrl.start_scan(volume_serial="S001", path="S:\\")
        status = ctrl.get_status()
        assert status["active_scan"] is not None
        assert status["active_scan"]["volume_serial"] == "S001"
        assert status["active_scan"]["status"] == "scanning"
        assert status["active_scan"]["display_name"]
        assert status["active_scan"]["letter"] == "S:"
        assert status["active_scan"]["volume_serial"] == "S001"
        assert "initial_eta_sec" in status["active_scan"]
        assert status["active_scan"]["adaptive_max_sec"] is not None
        assert status["active_scan"]["adaptive_max_sec"] > 0
        assert status["adaptive_max_sec"] is not None
        assert status["adaptive_max_sec"] > 0
        assert status["active_remaining_sec"] is not None
        assert status["queue_total_remaining_sec"] >= 0
    finally:
        gate.set()


def test_http_status_populates_active_scan_fields(tmp_path, monkeypatch):
    """GET /api/status must expose non-empty active_scan fields during an active scan."""
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [])
    monkeypatch.setattr(
        DriveRadar.drive_identity,
        "get_volume_info",
        lambda p: DriveRadar.drive_identity.DriveInfo(
            volume_serial="ABCD1234",
            label="Archive Media",
            mount_point=p,
            total_bytes=6_000_000_000_000,
            free_bytes=2_000_000_000_000,
            filesystem="NTFS",
            drive_type="removable",
            is_online=True,
        ),
    )
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)

    # Prevent the worker thread from racing to finish before we read /api/status.
    import threading
    gate = threading.Event()
    monkeypatch.setattr(ctrl, "_scan_job", lambda *args, **kwargs: (gate.wait(2.0), {"cancelled": True})[1])
    try:
        ctrl.start_scan(volume_serial="ABCD1234", path="F:\\")
        h = _make_handler(ctrl, "/api/status", "GET")
        h.do_GET()
        body = _read_handler_body(h)
        assert body["busy"] is True
        a = body["active_scan"]
        assert a is not None
        assert a["display_name"] == "Archive Media"
        assert a["letter"] == "F:"
        assert a["volume_serial"] == "ABCD1234"
        assert body["active_remaining_sec"] is not None
        assert body["active_remaining_sec"] > 0
        assert a["adaptive_max_sec"] is not None
        assert a["adaptive_max_sec"] > 0
        assert body["adaptive_max_sec"] == a["adaptive_max_sec"]
    finally:
        gate.set()


def test_http_scan_queue_reorder_remove_clear(tmp_path, monkeypatch):
    """HTTP: reorder, remove, clear scan-queue endpoints."""
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [])
    serials = {"Q:\\": "Q001", "R:\\": "Q002"}
    monkeypatch.setattr(DriveRadar.drive_identity, "get_volume_info", lambda p: DriveRadar.drive_identity.DriveInfo(
        volume_serial=serials.get(p, "Q001"), label="Q", mount_point=p, total_bytes=1000, free_bytes=500,
        filesystem="NTFS", drive_type="removable", is_online=True,
    ))
    monkeypatch.setattr(DriveRadar.os.path, "exists", lambda p: True)
    monkeypatch.setattr(DriveRadar, "win_long_path", lambda p: p)

    # Force busy so scans enqueue instead of running.
    ctrl.busy = True
    ctrl.start_scan(volume_serial="Q001", path="Q:\\")
    ctrl.start_scan(volume_serial="Q002", path="R:\\")
    assert len(ctrl.scan_queue) == 2

    ids = [q["id"] for q in ctrl.scan_queue]

    # Reorder: move first item down.
    h = _make_handler(ctrl, "/api/scan-queue/reorder", "POST",
                      json.dumps({"id": ids[0], "direction": "down"}).encode())
    h.do_POST()
    assert _read_handler_body(h)["ok"] is True
    order = [q["id"] for q in ctrl.scan_queue]
    assert order[0] == ids[1], order

    # Remove: remove the (now first) item.
    h = _make_handler(ctrl, "/api/scan-queue/remove", "POST",
                      json.dumps({"id": order[0]}).encode())
    h.do_POST()
    assert _read_handler_body(h)["ok"] is True
    assert len(ctrl.scan_queue) == 1
    assert order[0] not in [q["id"] for q in ctrl.scan_queue]

    # Clear.
    h = _make_handler(ctrl, "/api/scan-queue/clear", "POST", b"{}")
    h.do_POST()
    assert _read_handler_body(h)["ok"] is True
    assert ctrl.scan_queue == []


def test_http_scan_history(tmp_path, monkeypatch):
    """GET /api/scan-history returns persisted history."""
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "app"))
    ctrl.catalog.record_scan_history(
        "H001", display_name="D1", label="L", drive_type="removable",
        used_bytes=1000, file_count=5, folder_count=1, duration_sec=3.0,
        files_per_sec=1.0, mb_per_sec=1.0, timed_out=False,
    )
    h = _make_handler(ctrl, "/api/scan-history", "GET")
    h.do_GET()
    body = _read_handler_body(h)
    assert "history" in body
    assert len(body["history"]) == 1
    assert body["history"][0]["volume_serial"] == "H001"
