# -*- coding: utf-8 -*-
import json
import os
from pathlib import Path

import pytest

from conftest import make_drive, write_file
from radar_core.mapper import QUARANTINE_PREFIX
from radar_core.orchestrator import (
    DriveDisconnectedError,
    DrivesNotConnectedError,
    Orchestrator,
    UnsafeOverwriteError,
)
from radar_core.radar_engine import compute_full_sha256


def _make_orch(tmp_path, drives):
    app_dir = tmp_path / "app"
    online = list(drives)
    orch = Orchestrator(
        str(app_dir / "driveradar_catalog.db"),
        app_dir=str(app_dir),
        manifests_dir=str(app_dir / "manifests"),
        connected_provider=lambda: list(online),
    )
    return orch, online


def test_fleet_discovery_progress_and_label_binding(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    orch, online = _make_orch(tmp_path, [drive_a, drive_b])

    orch.register_drive("Archive A")
    orch.register_drive("Archive B")
    orch.register_drive("Archive C")
    fp = orch.get_fleet_progress(connected=[drive_a])
    assert fp["total"] == 3
    assert fp["mapped"] == 0
    assert fp["mapped_label"] == "0/3"
    assert set(fp["pending_names"]) == {"Archive A", "Archive B", "Archive C"}

    mapped = orch.map_connected([drive_b], auto_register=False, bind_pending_label=True)
    assert len(mapped) == 1
    assert mapped[0]["display_name"] == "Archive B"
    assert mapped[0]["volume_serial"] == "BB000002"
    fp = orch.get_fleet_progress(connected=[drive_b])
    assert fp["total"] == 3 and fp["mapped"] == 1 and fp["scanned"] == 0
    assert fp["mapped_label"] == "1/3"

    orch.record_scan("BB000002", label="Archive B", file_count=5, total_indexed_bytes=500)
    fp = orch.get_fleet_progress(connected=[drive_b])
    assert fp["mapped"] == 1 and fp["scanned"] == 1
    fp_unplugged = orch.get_fleet_progress(connected=[drive_a])
    assert "Archive B" in fp_unplugged["offline_mapped_names"]

    # Unknown drive auto-registration discovers a brand-new drive.
    drive_c = make_drive(tmp_path, "DriveC", "CC000003", "Fresh USB")
    orch.map_connected([drive_c], auto_register=True)
    fp2 = orch.get_fleet_progress(connected=[drive_c])
    assert fp2["total"] == 4 and fp2["mapped"] == 2


def test_minimized_swap_batching_order_and_readiness(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    content_a = b"dup-on-a" * 100
    content_b = b"dup-on-b" * 100
    write_file(a, "Old/dup.bin", content_a)
    write_file(b, "Old/dupB.bin", content_b)
    write_file(a, "Rush/existing.bin", b"copy-source" * 100)
    write_file(a, "Projects/Proj/main.txt", b"project-main")
    write_file(a, "Projects/Proj/Sub/data.bin", b"project-data" * 50)
    sha_a = compute_full_sha256(str(a / "Old" / "dup.bin"))
    sha_b = compute_full_sha256(str(b / "Old" / "dupB.bin"))

    orch, online = _make_orch(tmp_path, [drive_a, drive_b])
    actions = [
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": 1, "sha256": sha_a,
         "files": [{"volume_serial": "AA000001", "rel_path": "Old/dup.bin",
                    "size": len(content_a), "sha256": sha_a}]},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": 2, "sha256": sha_b,
         "files": [{"volume_serial": "BB000002", "rel_path": "Old/dupB.bin",
                    "size": len(content_b), "sha256": sha_b}]},
        {"action": "COPY_BACKUP", "source_drive": "AA000001", "source_path": "Rush/existing.bin",
         "dest_drive": "BB000002", "dest_path": "Backups/existing.bin"},
        {"action": "MOVE_PROJECT", "source_drive": "AA000001", "source_path": "Projects/Proj",
         "dest_drive": "BB000002", "dest_path": "Moved/Proj"},
    ]
    enq = orch.enqueue_actions(actions)
    assert enq["operations_queued"] == 4
    assert len(enq["batch_ids"]) == 3

    batches = orch.get_batches(connected=[drive_a, drive_b])
    assert [b["phase"] for b in batches] == ["A", "A", "B"]
    # All single-drive batches precede the two-drive batch.
    phases = [b["phase"] for b in batches]
    assert phases.index("B") > max(i for i, p in enumerate(phases) if p == "A")
    singles = [b for b in batches if b["batch_type"] == "single"]
    twos = [b for b in batches if b["batch_type"] == "two_drive"]
    assert len(singles) == 2 and len(twos) == 1
    assert all(len(b["required_serials"]) == 1 for b in singles)
    assert twos[0]["required_serials"] == ["AA000001", "BB000002"]
    assert len(twos[0]["operations"]) == 2
    assert {op["action_type"] for op in twos[0]["operations"]} == {"COPY_BACKUP", "MOVE_PROJECT"}

    # Readiness lights up per connected volume serials.
    online[:] = [drive_a]
    batches_a_only = orch.get_batches(connected=[drive_a])
    single_a = next(b for b in batches_a_only if b["phase"] == "A" and b["required_serials"] == ["AA000001"])
    single_b = next(b for b in batches_a_only if b["phase"] == "A" and b["required_serials"] == ["BB000002"])
    two = next(b for b in batches_a_only if b["batch_type"] == "two_drive")
    assert single_a["ready"] is True and single_a["can_start"] is True
    assert single_b["ready"] is False and single_b["can_start"] is False
    assert single_b["missing_serials"] == ["BB000002"]
    assert two["ready"] is False and two["can_start"] is False
    assert two["missing_serials"] == ["BB000002"]

    with pytest.raises(DrivesNotConnectedError) as excinfo:
        orch.execute_batch(two["id"])
    assert excinfo.value.missing_serials == ["BB000002"]

    online[:] = [drive_a, drive_b]
    batches_both = orch.get_batches(connected=[drive_a, drive_b])
    two_both = next(b for b in batches_both if b["batch_type"] == "two_drive")
    assert two_both["ready"] is True and two_both["can_start"] is True
    assert single_b["id"] in [b["id"] for b in batches_both]


def test_quarantine_atomic_move_and_one_click_undo(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    a = Path(drive_a.mount_point)
    content = b"quarantine-duplicate-content" * 200
    master = write_file(a, "Rush/master.bin", content)
    dup = write_file(a, "Old/dup.bin", content)
    sha = compute_full_sha256(str(dup))

    orch, online = _make_orch(tmp_path, [drive_a])
    enq = orch.enqueue_actions([
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": 7, "sha256": sha,
         "files": [{"volume_serial": "AA000001", "rel_path": "Old/dup.bin",
                    "size": len(content), "sha256": sha}]}
    ])
    batch_id = enq["batch_ids"][0]
    res = orch.execute_batch(batch_id)
    assert res["status"] == "completed"
    assert res["completed_files"] == 1 and res["total_files"] == 1
    assert res["operations_done"] == 1 and res["operations_total"] == 1
    assert not dup.exists()
    assert master.exists() and master.read_bytes() == content

    q_dirs = list(a.glob(f"{QUARANTINE_PREFIX}*"))
    assert len(q_dirs) == 1
    q_file = q_dirs[0] / "Old" / "dup.bin"
    assert q_file.exists() and q_file.read_bytes() == content

    manifest_path = Path(res["manifest_path"])
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["tool"] == "DriveRadar"
    assert manifest["version"] == "3.0"
    assert manifest["moved_count"] == 1
    entry = manifest["entries"][0]
    assert os.path.normcase(entry["original_path"]) == os.path.normcase(str(dup))
    assert os.path.normcase(entry["quarantine_path"]) == os.path.normcase(str(q_file))
    assert entry["sha256"] == sha

    listed = orch.list_manifests()
    assert any(m["path"] == str(manifest_path) and m["moved_count"] == 1 for m in listed)

    # 1-click undo restores the original file and removes it from quarantine.
    undo = orch.undo_manifest(str(manifest_path))
    assert undo["restored_count"] == 1
    assert undo["errors"] == []
    assert dup.exists() and dup.read_bytes() == content
    assert not q_file.exists()
    manifest_after = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest_after.get("undone_at")
    assert manifest_after.get("last_undo_restored") == 1


def test_quarantine_requires_full_sha256_match_and_fails_closed(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    a = Path(drive_a.mount_point)
    dup = write_file(a, "Old/dup.bin", b"original-content" * 50)
    wrong_sha = "0" * 64
    orch, online = _make_orch(tmp_path, [drive_a])
    enq = orch.enqueue_actions([
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": 1, "sha256": wrong_sha,
         "files": [{"volume_serial": "AA000001", "rel_path": "Old/dup.bin",
                    "size": 800, "sha256": wrong_sha}]}
    ])
    res = orch.execute_batch(enq["batch_ids"][0])
    assert res["status"] == "failed"
    assert "SHA-256" in res["error"]
    assert dup.exists()
    assert list(a.glob(f"{QUARANTINE_PREFIX}*")) == []


def test_copy_backup_and_move_project_verify_then_quarantine_source(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    src_backup = write_file(a, "Rush/existing.bin", b"backup-source" * 300)
    main_bytes = b"project-main"
    data_bytes = b"project-data" * 100
    proj_a = write_file(a, "Projects/Proj/main.txt", main_bytes)
    proj_b = write_file(a, "Projects/Proj/Sub/data.bin", data_bytes)

    orch, online = _make_orch(tmp_path, [drive_a, drive_b])
    enq = orch.enqueue_actions([
        {"action": "COPY_BACKUP", "source_drive": "AA000001", "source_path": "Rush/existing.bin",
         "dest_drive": "BB000002", "dest_path": "Backups/existing.bin"},
        {"action": "MOVE_PROJECT", "source_drive": "AA000001", "source_path": "Projects/Proj",
         "dest_drive": "BB000002", "dest_path": "Moved/Proj"},
    ])
    assert len(enq["batch_ids"]) == 1
    batch_id = enq["batch_ids"][0]
    res = orch.execute_batch(batch_id)
    assert res["status"] == "completed"
    assert res["completed_files"] == 3
    assert res["operations_done"] == 2

    # COPY_BACKUP copies and verifies; source untouched.
    dst_backup = b / "Backups" / "existing.bin"
    assert dst_backup.exists() and dst_backup.read_bytes() == src_backup.read_bytes()
    assert src_backup.exists()

    # MOVE_PROJECT copied & verified destination, then quarantined source files.
    dst_main = b / "Moved" / "Proj" / "main.txt"
    dst_data = b / "Moved" / "Proj" / "Sub" / "data.bin"
    assert dst_main.read_bytes() == main_bytes
    assert dst_data.read_bytes() == data_bytes
    assert not proj_a.exists() and not proj_b.exists()

    q_dirs = list(a.glob(f"{QUARANTINE_PREFIX}*"))
    assert len(q_dirs) == 1
    q_main = q_dirs[0] / "Projects" / "Proj" / "main.txt"
    q_data = q_dirs[0] / "Projects" / "Proj" / "Sub" / "data.bin"
    assert q_main.read_bytes() == dst_main.read_bytes()
    assert q_data.read_bytes() == dst_data.read_bytes()
    # Never hard-deleted: both source files still exist inside quarantine.
    assert q_main.exists() and q_data.exists()

    manifest_path = Path(res["manifest_path"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["moved_count"] == 2
    assert {e["action_type"] for e in manifest["entries"]} == {"MOVE_PROJECT"}
    assert all(e.get("dest_path") for e in manifest["entries"])


def test_runtime_refuses_overwriting_larger_file(tmp_path):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    a = Path(drive_a.mount_point)
    orch, online = _make_orch(tmp_path, [drive_a])
    src = write_file(a, "small.mp4", b"s" * 100)
    dst = write_file(a, "master.mp4", b"m" * 500)
    with pytest.raises(UnsafeOverwriteError):
        orch._copy_file_verified(str(src), str(dst), expected_sha256=None, overwrite=True)
    assert dst.read_bytes() == b"m" * 500


def test_resumability_after_disconnect_copy_backup(tmp_path, monkeypatch):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    f1 = write_file(a, "Source/f1.bin", b"file-one-" * 400)
    f2 = write_file(a, "Source/f2.bin", b"file-two-" * 300)
    f3 = write_file(a, "Source/f3.bin", b"file-three-" * 200)

    orch, online = _make_orch(tmp_path, [drive_a, drive_b])
    enq = orch.enqueue_actions([
        {"action": "COPY_BACKUP", "source_drive": "AA000001", "source_path": "Source",
         "dest_drive": "BB000002", "dest_path": "Backup"}
    ])
    batch_id = enq["batch_ids"][0]
    orig_copy = orch._copy_file_verified
    first_run_calls = []

    def flaky_copy(src, dst, *args, **kwargs):
        res = orig_copy(src, dst, *args, **kwargs)
        first_run_calls.append(os.path.basename(src))
        if len(first_run_calls) == 1:
            online.clear()  # simulate USB drive unplugged mid-job
        return res

    monkeypatch.setattr(orch, "_copy_file_verified", flaky_copy)
    res = orch.execute_batch(batch_id)
    assert res["status"] == "paused"
    assert res["total_files"] == 3
    assert res["completed_files"] == 1
    assert first_run_calls == ["f1.bin"]
    assert (b / "Backup" / "f1.bin").read_bytes() == f1.read_bytes()
    assert not (b / "Backup" / "f2.bin").exists()
    assert not (b / "Backup" / "f3.bin").exists()
    assert f1.exists() and f2.exists() and f3.exists()

    batches = orch.get_batches(connected=[drive_a])
    paused_batch = next(x for x in batches if x["id"] == batch_id)
    assert paused_batch["status"] == "paused"
    assert paused_batch["can_start"] is False

    # Reconnect and resume: must start from the exact next file (f2), not redo f1.
    online[:] = [drive_a, drive_b]
    second_run_calls = []

    def tracking_copy(src, dst, *args, **kwargs):
        second_run_calls.append(os.path.basename(src))
        return orig_copy(src, dst, *args, **kwargs)

    monkeypatch.setattr(orch, "_copy_file_verified", tracking_copy)
    batches_ready = orch.get_batches(connected=[drive_a, drive_b])
    ready_batch = next(x for x in batches_ready if x["id"] == batch_id)
    assert ready_batch["can_start"] is True

    res2 = orch.execute_batch(batch_id)
    assert res2["status"] == "completed"
    assert res2["resumed"] is True
    assert res2["completed_files"] == 3 and res2["total_files"] == 3
    assert second_run_calls == ["f2.bin", "f3.bin"]
    assert (b / "Backup" / "f1.bin").read_bytes() == f1.read_bytes()
    assert (b / "Backup" / "f2.bin").read_bytes() == f2.read_bytes()
    assert (b / "Backup" / "f3.bin").read_bytes() == f3.read_bytes()


def test_move_project_never_quarantines_source_before_verified_copy(tmp_path, monkeypatch):
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    p1 = write_file(a, "Proj/a.bin", b"project-a-" * 300)
    p2 = write_file(a, "Proj/b.bin", b"project-b-" * 200)

    orch, online = _make_orch(tmp_path, [drive_a, drive_b])
    enq = orch.enqueue_actions([
        {"action": "MOVE_PROJECT", "source_drive": "AA000001", "source_path": "Proj",
         "dest_drive": "BB000002", "dest_path": "Moved/Proj"}
    ])
    batch_id = enq["batch_ids"][0]
    orig_move = orch._move_to_quarantine
    state = {"tripped": False}

    def drop_before_quarantine(src_path, quarantine_path, seq):
        if not state["tripped"]:
            state["tripped"] = True
            raise DriveDisconnectedError("simulated disconnect before source quarantine")
        return orig_move(src_path, quarantine_path, seq)

    monkeypatch.setattr(orch, "_move_to_quarantine", drop_before_quarantine)
    res = orch.execute_batch(batch_id)
    assert res["status"] == "paused"
    # Destination copy verified and persisted, but source files are still untouched.
    assert (b / "Moved" / "Proj" / "a.bin").read_bytes() == p1.read_bytes()
    assert p1.exists() and p2.exists()
    assert list(a.glob(f"{QUARANTINE_PREFIX}*")) == []

    monkeypatch.setattr(orch, "_move_to_quarantine", orig_move)
    res2 = orch.execute_batch(batch_id)
    assert res2["status"] == "completed"
    assert res2["completed_files"] == 2
    assert not p1.exists() and not p2.exists()
    assert (b / "Moved" / "Proj" / "a.bin").read_bytes() == b"project-a-" * 300
    assert (b / "Moved" / "Proj" / "b.bin").read_bytes() == b"project-b-" * 200
    q_dirs = list(a.glob(f"{QUARANTINE_PREFIX}*"))
    assert len(q_dirs) == 1
    assert (q_dirs[0] / "Proj" / "a.bin").read_bytes() == b"project-a-" * 300
    assert (q_dirs[0] / "Proj" / "b.bin").read_bytes() == b"project-b-" * 200
    manifest = json.loads(Path(res2["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["moved_count"] == 2
