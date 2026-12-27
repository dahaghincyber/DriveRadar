# -*- coding: utf-8 -*-
"""Tests for v3.7.0: reliable SHA-256 pause/resume + multi-file AI brief bundles."""

import hashlib
import io
import json
import threading
import time
from pathlib import Path

import DriveRadar
from conftest import make_drive, write_file
from radar_core import ai_bridge
from radar_core.radar_engine import (
    RadarEngine,
    compute_full_sha256,
)


def _wait_for(cond, deadline_sec=15.0, interval=0.05):
    deadline = time.time() + deadline_sec
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(interval)
    return cond()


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


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _two_drives_with_three_dups(tmp_path):
    """Two sharded drives whose files share identical row ids (1,2,3) per shard."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    contents = {
        1: b"clip-one-" * 400,
        2: b"clip-two-" * 400,
        3: b"clip-three-" * 400,
    }
    for i, data in contents.items():
        write_file(a, f"Rush/clip{i}.mp4", data)
        write_file(b, f"Collect/clip{i}.mp4", data)
    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)
    return engine, drive_a, drive_b, contents


# ---------------------------------------------------------------------------
# 1. Shard-safe SHA-256 persistence + pre-counted resume progress
# ---------------------------------------------------------------------------

def test_pause_mid_sha_persists_to_exact_shards_and_resume_precounts_progress(
    tmp_path, monkeypatch
):
    engine, drive_a, drive_b, contents = _two_drives_with_three_dups(tmp_path)
    pause_event = threading.Event()
    calls = []
    real_sha = compute_full_sha256

    def counting_sha(path, **kw):
        calls.append(path)
        if len(calls) == 3:
            pause_event.set()
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha)
    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b], pause_event=pause_event
    )
    assert findings.is_paused is True
    assert findings.verified_candidates == 3
    assert findings.total_candidates == 6

    # Both shards restart row ids at 1, yet hashes must land in the EXACT shard
    # (volume_serial) matching each file, never cross-contaminated by id alone.
    a_files = {f.rel_path: f for f in engine.catalog.get_files("AA000001")}
    b_files = {f.rel_path: f for f in engine.catalog.get_files("BB000002")}
    assert a_files["Rush/clip1.mp4"].file_id == 1
    assert b_files["Collect/clip1.mp4"].file_id == 1

    assert a_files["Rush/clip1.mp4"].full_sha256 == _sha(contents[1])
    assert a_files["Rush/clip2.mp4"].full_sha256 == _sha(contents[2])
    assert a_files["Rush/clip3.mp4"].full_sha256 == ""
    assert b_files["Collect/clip1.mp4"].full_sha256 == _sha(contents[1])
    assert b_files["Collect/clip2.mp4"].full_sha256 == ""
    assert b_files["Collect/clip3.mp4"].full_sha256 == ""

    # Resume with a brand-new engine instance against the same catalog.
    engine2 = RadarEngine(str(tmp_path / "app"))
    resumed_calls = []
    progress_events = []
    real_sha2 = compute_full_sha256

    def counting_sha2(path, **kw):
        resumed_calls.append(path)
        return real_sha2(path, **kw)

    def progress_cb(stage, pct, detail=""):
        progress_events.append((stage, float(pct), detail))

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha2)
    findings2 = engine2.analyze_fleet(
        online_drives=[drive_a, drive_b], progress_cb=progress_cb
    )
    assert findings2.is_paused is False
    assert len(resumed_calls) == 3, f"only the 3 remaining files may be hashed: {resumed_calls}"
    verified_paths = {str(Path(p)) for p in calls[:3]}
    assert verified_paths.isdisjoint({str(Path(p)) for p in resumed_calls})

    # Pre-counted progress must start at the previous percentage, never 0%.
    sha_events = [e for e in progress_events if e[0] == "Verifying full SHA-256"]
    assert sha_events, progress_events
    first_stage, first_pct, first_detail = sha_events[0]
    assert "Resuming" in first_detail
    assert first_pct > 20.0, f"progress restarted from scratch: {first_pct}"
    verified_bytes = len(contents[1]) * 2 + len(contents[2])
    total_bytes = 2 * sum(len(v) for v in contents.values())
    expected_pct = 20.0 + 60.0 * (verified_bytes / total_bytes)
    assert abs(first_pct - expected_pct) < 0.01, (first_pct, expected_pct)
    assert all(pct >= first_pct - 0.01 for _, pct, _ in sha_events)

    all_rows = {f.rel_path: f for f in engine2.catalog.get_files()}
    assert all(f.full_sha256 for f in all_rows.values())
    assert len(findings2.clusters) == 3


# ---------------------------------------------------------------------------
# 2. AppController paused_job preserves stage + target serials (never "scan")
# ---------------------------------------------------------------------------

def _install_controller(tmp_path, monkeypatch):
    app_dir = tmp_path / "ctrl_app"
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    contents = {1: b"one-" * 500, 2: b"two-" * 500, 3: b"three-" * 500}
    for i, data in contents.items():
        write_file(a, f"Rush/clip{i}.mp4", data)
        write_file(b, f"Collect/clip{i}.mp4", data)
    ctrl.engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    ctrl.engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)
    ctrl.findings = ctrl.engine.analyze_fleet(
        online_drives=[drive_a, drive_b], verify_sha=False
    )
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive_a, drive_b])
    return ctrl, drive_a, drive_b, contents


def test_api_pause_during_fleet_analyze_saves_analyze_job_and_resume_skips_hashes(
    tmp_path, monkeypatch
):
    ctrl, drive_a, drive_b, contents = _install_controller(tmp_path, monkeypatch)
    calls = []
    real_sha = compute_full_sha256

    def pause_on_third(path, **kw):
        calls.append(path)
        if len(calls) == 3:
            ctrl.pause()
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", pause_on_third)
    ctrl.start_analyze()
    assert _wait_for(lambda: ctrl._paused_job is not None and not ctrl.busy, 20)

    saved = ctrl._paused_job
    assert saved is not None
    assert saved["job_type"] == "analyze"
    assert saved.get("target_serials") == []
    assert saved["verified_candidates"] == 3
    assert saved["total_candidates"] == 6
    assert saved["percent"] > 20.0
    assert "paused_at" in saved
    # Persisted in SQLite settings too.
    assert ctrl.catalog.get_setting("paused_job")

    # Resume must NOT re-walk folders and must NOT re-hash verified files.
    def fail_index(*args, **kw):
        raise AssertionError("resume must not call index_drive()")

    monkeypatch.setattr(ctrl.engine, "index_drive", fail_index)
    resumed_calls = []
    real_sha2 = compute_full_sha256

    def counting_sha2(path, **kw):
        resumed_calls.append(path)
        return real_sha2(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha2)
    res = ctrl.resume()
    assert res["resumed"] is True
    assert _wait_for(lambda: not ctrl.busy, 20)
    assert len(resumed_calls) == 3, resumed_calls
    assert ctrl._paused_job is None
    assert all(f.full_sha256 for f in ctrl.catalog.get_files())


def test_api_pause_during_verify_sha_saves_verify_sha_job_with_targets(tmp_path, monkeypatch):
    ctrl, drive_a, drive_b, contents = _install_controller(tmp_path, monkeypatch)
    ctrl.catalog.set_drive_skip_auto_sha("AA000001", True)
    calls = []
    real_sha = compute_full_sha256

    def pause_on_second(path, **kw):
        calls.append(path)
        if len(calls) == 2:
            ctrl.pause()
        return real_sha(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", pause_on_second)
    ctrl.start_verify_sha("AA000001")
    assert _wait_for(lambda: ctrl._paused_job is not None and not ctrl.busy, 20)

    saved = ctrl._paused_job
    assert saved is not None
    assert saved["job_type"] == "verify_sha"
    assert saved["target_serials"] == ["AA000001"]
    assert saved["ignore_skip_flag"] is True
    assert saved["verified_candidates"] == 2
    assert saved["total_candidates"] == 6
    assert saved["percent"] > 20.0

    monkeypatch.setattr(
        ctrl.engine, "index_drive",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("resume must not re-index")),
    )
    resumed_calls = []
    real_sha2 = compute_full_sha256

    def counting_sha2(path, **kw):
        resumed_calls.append(path)
        return real_sha2(path, **kw)

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", counting_sha2)
    res = ctrl.resume()
    assert res["resumed"] is True
    assert res["job"]["job_type"] == "verify_sha"
    assert _wait_for(lambda: not ctrl.busy, 20)
    assert len(resumed_calls) == 4, resumed_calls
    assert all(f.full_sha256 for f in ctrl.catalog.get_files())


# ---------------------------------------------------------------------------
# 3. Summary bundle export
# ---------------------------------------------------------------------------

def _build_wide_fleet(tmp_path, top_count=210):
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)

    # Duplicate pair across the two drives.
    shared = b"shared-movie-" * 800
    write_file(a, "Project_Master/clip.mp4", shared)
    write_file(b, "Copied_Project/clip.mp4", shared)

    # Wide set of top-level projects (>400 summary tree lines across 2 levels).
    for i in range(top_count):
        write_file(a, f"Project_{i:03d}/Sub_{i:03d}/clip.bin", f"unique-{i}".encode() * 20)
    # Noisy tool/camera leaf folders + an empty 0-byte folder.
    write_file(a, "Adobe Premiere Pro Auto-Save/render.bin", b"autosave" * 10)
    write_file(a, "M4ROOT/CLIP/clip.bin", b"camera" * 10)
    (a / "Empty_Zero_Folder").mkdir(parents=True, exist_ok=True)

    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)
    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b],
        large_folder_threshold=5000,
    )
    return engine, findings, drive_a, drive_b, a, b


def test_summary_bundle_has_fleet_brief_per_drive_files_rollup_and_all_top_folders(tmp_path):
    engine, findings, drive_a, drive_b, a, b = _build_wide_fleet(tmp_path, top_count=210)
    res = ai_bridge.export_brief_bundle(
        engine, findings, mode="summary", output_dir=str(tmp_path / "selected"), calendar="gregorian"
    )
    bundle = Path(res["output_dir"])
    assert bundle.is_dir()
    assert bundle.name.startswith("DriveRadar_Summary_")
    assert bundle.parent == tmp_path / "selected"

    main = Path(res["main_file"])
    assert main.name == "00_Fleet_Summary_AI_Brief.txt"
    assert main.is_file()

    names = {f["name"] for f in res["files"]}
    assert "00_Fleet_Summary_AI_Brief.txt" in names
    drive_files = [f for f in res["files"] if f["name"].startswith("Drive_") and f["name"].endswith("_Summary.txt")]
    assert len(drive_files) == 2
    assert any("Archive_A" in f["name"] and "AA000001" in f["name"] for f in drive_files)
    assert any("Archive_B" in f["name"] and "BB000002" in f["name"] for f in drive_files)
    for f in res["files"]:
        assert Path(f["path"]).is_file()
        assert f["size_bytes"] > 0
        assert f["size_fmt"]
    assert res["total_bytes"] == sum(f["size_bytes"] for f in res["files"])
    assert res["preview"]
    assert len(res["preview"].encode("utf-8")) <= ai_bridge.BRIEF_PREVIEW_MAX_BYTES

    main_text = main.read_text(encoding="utf-8")
    assert "SUMMARY MODE" in main_text
    assert "FLEET CAPACITY TABLE" in main_text
    assert "FOLDER-LEVEL DUPLICATE ROLLUP MATRIX" in main_text
    assert "Copied_Project" in main_text
    assert "Project_Master" in main_text
    assert "STRICT SYSTEM PROMPT" in main_text
    assert "QUARANTINE_DUPLICATES" in main_text
    assert "Drive_" in main_text and "_Summary.txt" in main_text

    # Every top-level project must appear in the per-drive summary file: no 400-line truncation.
    drive_a_file = next(Path(f["path"]) for f in drive_files if "AA000001" in f["name"])
    drive_a_text = drive_a_file.read_text(encoding="utf-8")
    assert "SMART PROJECT TREE" in drive_a_text
    for i in range(210):
        assert f"Project_{i:03d}" in drive_a_text, f"missing top-level Project_{i:03d}"
    assert "truncated" not in drive_a_text.lower()
    assert "noisy tool/camera folder" in drive_a_text
    assert "empty 0-byte folder" in drive_a_text
    # Depth-3 breadth-first: second-level subfolder is included too.
    assert "Sub_209" in drive_a_text
    # Drive-specific duplicate summary present.
    assert "DRIVE DUPLICATE SUMMARY" in drive_a_text


# ---------------------------------------------------------------------------
# 4. Detailed bundle export (untruncated trees + major/small split)
# ---------------------------------------------------------------------------

def _write_sparse(path: Path, size: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.seek(size - 1)
        f.write(b"\x01")


def test_detailed_bundle_untruncated_drive_trees_and_100mb_split(tmp_path):
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)

    # Major duplicate cluster >= 100 MB (sparse files keep the test fast).
    big_size = 101 * 1024 * 1024
    _write_sparse(a / "Big/Major_Clip.mov", big_size)
    _write_sparse(b / "Copied_Big/Major_Clip.mov", big_size)

    # Small duplicate cluster < 100 MB.
    small = b"small-shared-" * 300
    write_file(a, "Small/Mini.mp4", small)
    write_file(b, "Collect/Mini.mp4", small)

    # >400 folder lines to prove the detailed full tree is NOT capped at 400.
    for i in range(230):
        write_file(a, f"Full_{i:03d}/Level2_{i:03d}/clip.bin", f"f-{i}".encode() * 10)

    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)
    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b],
        large_folder_threshold=5000,
        verification_mode="quick_hash",
    )
    assert any(c.size >= big_size for c in findings.clusters)
    assert any(c.size < big_size for c in findings.clusters)

    res = ai_bridge.export_brief_bundle(
        engine, findings, mode="detailed", output_dir=str(tmp_path / "selected"), calendar="gregorian"
    )
    bundle = Path(res["output_dir"])
    assert bundle.name.startswith("DriveRadar_Detailed_")
    names = {f["name"] for f in res["files"]}
    assert "00_Fleet_Overview_and_Prompt.txt" in names
    assert "01_Duplicates_Major_100MB_Plus.txt" in names
    assert "02_Duplicates_Under_100MB.txt" in names
    assert "03_Trim_Collisions_Full.txt" in names
    drive_full = [n for n in names if n.startswith("Drives/") and n.endswith("_Full_Tree.txt")]
    assert len(drive_full) == 2

    major_text = (bundle / "01_Duplicates_Major_100MB_Plus.txt").read_text(encoding="utf-8")
    small_text = (bundle / "02_Duplicates_Under_100MB.txt").read_text(encoding="utf-8")
    assert "Major_Clip.mov" in major_text
    assert "Mini.mp4" not in major_text
    assert "Mini.mp4" in small_text
    assert "Major_Clip.mov" not in small_text

    overview = Path(res["main_file"]).read_text(encoding="utf-8")
    assert "DETAILED ARCHIVE OVERVIEW" in overview
    assert "FOLDER-LEVEL DUPLICATE ROLLUP MATRIX" in overview
    assert "STRICT SYSTEM PROMPT" in overview

    tree_file = bundle / next(n for n in drive_full if "AA000001" in n)
    tree_text = tree_file.read_text(encoding="utf-8")
    assert "UNTRUNCATED" in tree_text
    assert "truncated" not in tree_text.replace("UNTRUNCATED", "").lower()
    for i in range(230):
        assert f"Full_{i:03d}" in tree_text, f"missing Full_{i:03d} in full tree"
    assert len(tree_text.splitlines()) > 400


# ---------------------------------------------------------------------------
# 5. API endpoints: export modes, preview, reveal, choose folder
# ---------------------------------------------------------------------------

def test_api_export_brief_summary_detailed_preview_and_reveal(tmp_path, monkeypatch):
    ctrl, drive_a, drive_b, contents = _install_controller(tmp_path, monkeypatch)
    # Verify findings with full SHA so clusters exist.
    ctrl.findings = ctrl.engine.analyze_fleet(online_drives=[drive_a, drive_b])

    # Default summary export into an explicit output_dir.
    out_dir = tmp_path / "user_pick"
    h = _make_handler(
        ctrl,
        "/api/ai/export-brief",
        "POST",
        json.dumps({"mode": "summary", "output_dir": str(out_dir)}).encode(),
    )
    h.do_POST()
    body = _read_body(h)
    assert body["ok"] is True
    assert body["mode"] == "summary"
    assert Path(body["output_dir"]).is_dir()
    assert Path(body["output_dir"]).parent == out_dir
    assert Path(body["main_file"]).name == "00_Fleet_Summary_AI_Brief.txt"
    assert body["files"] and all("name" in f and "size_fmt" in f for f in body["files"])
    assert body["total_bytes"] > 0 and body["total_size_fmt"]
    assert "preview" in body and len(body["preview"].encode("utf-8")) <= 120 * 1024
    assert ctrl.last_brief_dir == body["output_dir"]
    assert ctrl.last_brief_main_file == body["main_file"]

    # Copy Brief preview always returns the compact summary brief.
    h = _make_handler(ctrl, "/api/ai/brief-preview?mode=summary", "GET")
    h.do_GET()
    prev = _read_body(h)
    assert "SUMMARY MODE" in prev["text"]
    assert prev["text"] == Path(body["main_file"]).read_text(encoding="utf-8")

    # Reveal endpoint opens the main report file.
    revealed = []
    monkeypatch.setattr(DriveRadar, "reveal_path_in_explorer", lambda p: revealed.append(p))
    h = _make_handler(ctrl, "/api/ai/reveal-brief", "POST", b"{}")
    h.do_POST()
    rev = _read_body(h)
    assert rev["ok"] is True
    assert revealed == [ctrl.last_brief_main_file]

    # choose_folder=True uses the native folder picker helper.
    picked = tmp_path / "picked_folder"
    picked.mkdir()
    monkeypatch.setattr(ctrl, "_pick_report_folder", lambda title="": str(picked))
    h = _make_handler(
        ctrl, "/api/ai/export-brief", "POST",
        json.dumps({"mode": "detailed", "choose_folder": True}).encode(),
    )
    h.do_POST()
    det = _read_body(h)
    assert det["ok"] is True
    assert det["mode"] == "detailed"
    assert Path(det["output_dir"]).parent == picked
    assert Path(det["main_file"]).name == "00_Fleet_Overview_and_Prompt.txt"

    # Cancelled folder picker returns cancelled without writing.
    monkeypatch.setattr(ctrl, "_pick_report_folder", lambda title="": None)
    h = _make_handler(
        ctrl, "/api/ai/export-brief", "POST",
        json.dumps({"mode": "summary", "choose_folder": True}).encode(),
    )
    h.do_POST()
    cancelled = _read_body(h)
    assert cancelled.get("cancelled") is True
