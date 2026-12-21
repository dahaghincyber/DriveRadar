# -*- coding: utf-8 -*-
"""Tests for the DriveRadar HTTP API (DriveRadar.py)."""
import io
from unittest import mock

import DriveRadar


def _make_handler(ctrl, path="/api/poll"):
    """Instantiate a request handler without opening a real socket."""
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


def test_api_poll_refreshes_last_ping(tmp_path, monkeypatch):
    """GET /api/poll must refresh ctrl.last_ping like every other endpoint."""
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path))
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [])

    fixed = [1_700_000_000.0]
    monkeypatch.setattr(DriveRadar.time, "time", lambda: fixed[0])

    handler = _make_handler(ctrl, "/api/poll")
    handler.do_GET()
    assert ctrl.last_ping == fixed[0], "/api/poll did not refresh ctrl.last_ping"

    fixed[0] += 10.0
    handler = _make_handler(ctrl, "/api/status")
    handler.do_GET()
    assert ctrl.last_ping == fixed[0], "/api/status did not refresh ctrl.last_ping"

    fixed[0] += 10.0
    handler = _make_handler(ctrl, "/api/drives")
    handler.do_POST()
    assert ctrl.last_ping == fixed[0], "POST /api/drives did not refresh ctrl.last_ping"


def test_watchdog_idle_timeout_is_90_seconds():
    import inspect

    src = inspect.getsource(DriveRadar.main)
    assert "> 90.0" in src, "idle watchdog timeout must be 90 seconds"
