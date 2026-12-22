# -*- coding: utf-8 -*-
"""Tests for the 3-tier duplicate verification strategy (v3.6.0)."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import DriveRadar
from conftest import make_drive, write_file
from radar_core import ai_bridge, radar_engine
from radar_core.orchestrator import Orchestrator
from radar_core.radar_engine import (
    DEFAULT_SMART_SHA_MAX_BYTES,
    RadarEngine,
    compute_adaptive_timeouts,
    compute_quick_hash,
)


def _setup_mixed_size_fleet(tmp_path: Path):
    """Create a drive with one small duplicate pair (10 KB) and one 'large' pair (250 KB)."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA100001", "Archive A")
    root = Path(drive_a.mount_point)

    small_bytes = b"small-dup-payload-" * 600  # ~10.8 KB
    large_bytes = b"large-rush-video-data-" * 12000  # ~264 KB

    write_file(root, "Rush/small.mp4", small_bytes, datetime(2022, 1, 1, 12, 0, 0))
    write_file(root, "Old/small_copy.mp4", small_bytes, datetime(2023, 1, 1, 12, 0, 0))
    write_file(root, "Rush/large.mov", large_bytes, datetime(2022, 1, 1, 12, 0, 0))
    write_file(root, "Old/large_copy.mov", large_bytes, datetime(2023, 1, 1, 12, 0, 0))

    engine.index_drive(str(root), calendar="gregorian", drive_info=drive_a)
    return engine, drive_a, root, small_bytes, large_bytes


def test_smart_hybrid_splits_small_full_sha_and_large_quick_hash(tmp_path: Path):
    engine, drive_a, root, small_bytes, large_bytes = _setup_mixed_size_fleet(tmp_path)
    threshold = 100 * 1024  # 100 KB separates small (~10.8 KB) from large (~264 KB)

    sha_called_paths = []
    orig_sha = radar_engine.compute_full_sha256

    def spy_sha(filepath, *args, **kwargs):
        sha_called_paths.append(Path(filepath).name)
        return orig_sha(filepath, *args, **kwargs)

    with patch.object(radar_engine, "compute_full_sha256", side_effect=spy_sha):
        findings = engine.analyze_fleet(
            online_drives=[drive_a],
            large_folder_threshold=10 ** 9,
            verification_mode="smart_hybrid",
            smart_sha_max_bytes=threshold,
        )

    assert len(findings.clusters) == 2
    assert findings.unverified_clusters == []

    by_name = {c.master.name: c for c in findings.clusters}
    small_c = by_name["small.mp4"]
    large_c = by_name["large.mov"]

    assert small_c.verified is True
    assert small_c.verification_method == "full_sha256"
    assert small_c.verification == "full_sha256"
    assert len(small_c.sha256) == 64

    assert large_c.verified is True
    assert large_c.verification_method == "quick_hash_large"
    assert large_c.verification == "quick_hash_large"
    assert large_c.sha256 == ""
    assert len(large_c.quick_hash) == 64

    # Full SHA-256 must ONLY have been called for the small files, never the large files.
    assert set(sha_called_paths) == {"small.mp4", "small_copy.mp4"}
    assert "large.mov" not in sha_called_paths
    assert "large_copy.mov" not in sha_called_paths

    # Serialization and AI Brief include verification_method.
    payload = findings.to_dict()
    methods = {c["master"]["name"]: c["verification_method"] for c in payload["clusters"]}
    assert methods == {"small.mp4": "full_sha256", "large.mov": "quick_hash_large"}

    brief = ai_bridge.build_ai_brief(engine, findings, calendar="gregorian")
    assert "verification_method=full_sha256" in brief
    assert "verification_method=quick_hash_large" in brief


def test_quick_hash_mode_skips_all_full_sha_reads(tmp_path: Path):
    engine, drive_a, _root, _small_bytes, _large_bytes = _setup_mixed_size_fleet(tmp_path)

    with patch.object(
        radar_engine,
        "compute_full_sha256",
        side_effect=AssertionError("compute_full_sha256 must not be called in quick_hash mode"),
    ):
        findings = engine.analyze_fleet(
            online_drives=[drive_a],
            large_folder_threshold=10 ** 9,
            verification_mode="quick_hash",
            smart_sha_max_bytes=1,
        )

    assert len(findings.clusters) == 2
    assert findings.unverified_clusters == []
    for c in findings.clusters:
        assert c.verified is True
        assert c.verification_method == "quick_hash"
        assert c.verification == "quick_hash"
        assert c.sha256 == ""
        assert len(c.quick_hash) == 64


def test_strict_sha256_mode_hashes_large_files_too(tmp_path: Path):
    engine, drive_a, _root, _small_bytes, _large_bytes = _setup_mixed_size_fleet(tmp_path)

    sha_called_paths = []
    orig_sha = radar_engine.compute_full_sha256

    def spy_sha(filepath, *args, **kwargs):
        sha_called_paths.append(Path(filepath).name)
        return orig_sha(filepath, *args, **kwargs)

    with patch.object(radar_engine, "compute_full_sha256", side_effect=spy_sha):
        findings = engine.analyze_fleet(
            online_drives=[drive_a],
            large_folder_threshold=10 ** 9,
            verification_mode="strict_sha256",
            smart_sha_max_bytes=100 * 1024,
        )

    assert len(findings.clusters) == 2
    assert findings.unverified_clusters == []
    for c in findings.clusters:
        assert c.verified is True
        assert c.verification_method == "full_sha256"
        assert len(c.sha256) == 64

    assert set(sha_called_paths) == {"small.mp4", "small_copy.mp4", "large.mov", "large_copy.mov"}


def test_ignore_skip_flag_forces_full_sha_even_in_quick_hash_mode(tmp_path: Path):
    engine, drive_a, _root, _small_bytes, _large_bytes = _setup_mixed_size_fleet(tmp_path)

    findings = engine.analyze_fleet(
        online_drives=[drive_a],
        large_folder_threshold=10 ** 9,
        target_serials={"AA100001"},
        ignore_skip_flag=True,
        verification_mode="quick_hash",
    )

    assert len(findings.clusters) == 2
    for c in findings.clusters:
        assert c.verification_method == "full_sha256"
        assert len(c.sha256) == 64


def test_compute_adaptive_timeouts_respects_verification_mode():
    class _FakeFile:
        def __init__(self, size: int, full_sha256: str = ""):
            self.size = size
            self.full_sha256 = full_sha256

    drive_info = {"drive_type": "removable", "total_bytes": 10 * 1024 ** 3, "used_bytes": 5 * 1024 ** 3}
    gb = 1024 ** 3
    mb = 1024 ** 2
    groups = [
        [_FakeFile(2 * gb), _FakeFile(2 * gb)],      # 4 GB total, >= 500 MB
        [_FakeFile(100 * mb), _FakeFile(100 * mb)],  # 200 MB total, < 500 MB
    ]

    t_strict = compute_adaptive_timeouts(
        drive_info, used_bytes=5 * gb, verification_mode="strict_sha256",
        smart_sha_max_bytes=DEFAULT_SMART_SHA_MAX_BYTES, candidate_groups=groups,
    )
    t_hybrid = compute_adaptive_timeouts(
        drive_info, used_bytes=5 * gb, verification_mode="smart_hybrid",
        smart_sha_max_bytes=DEFAULT_SMART_SHA_MAX_BYTES, candidate_groups=groups,
    )
    t_quick = compute_adaptive_timeouts(
        drive_info, used_bytes=5 * gb, verification_mode="quick_hash",
        smart_sha_max_bytes=DEFAULT_SMART_SHA_MAX_BYTES, candidate_groups=groups,
    )

    assert t_strict["effective_sha_bytes"] == 4 * gb + 200 * mb
    assert t_hybrid["effective_sha_bytes"] == 200 * mb
    assert t_quick["effective_sha_bytes"] == 0
    assert t_quick["sha_stage_max_sec"] == 0.0
    assert t_hybrid["sha_stage_max_sec"] < t_strict["sha_stage_max_sec"]


def test_end_to_end_quarantine_and_undo_for_quick_hash_large_cluster(tmp_path: Path):
    engine, drive_a, root, _small_bytes, large_bytes = _setup_mixed_size_fleet(tmp_path)
    threshold = 100 * 1024

    findings = engine.analyze_fleet(
        online_drives=[drive_a],
        large_folder_threshold=10 ** 9,
        verification_mode="smart_hybrid",
        smart_sha_max_bytes=threshold,
    )
    large_c = next(c for c in findings.clusters if c.master.name == "large.mov")
    assert large_c.verification_method == "quick_hash_large"
    assert large_c.sha256 == ""

    dup_path = Path(large_c.duplicates[0].file.full_path)
    master_path = Path(large_c.master.full_path)
    assert dup_path.exists() and master_path.exists()

    plan_json = json.dumps({
        "schema_version": "1.0",
        "summary": "Quarantine large quick-hash duplicate",
        "advice": ["Safe quarantine via exact size + 3-point quick hash."],
        "actions": [
            {
                "action": "QUARANTINE_DUPLICATES",
                "cluster_id": large_c.cluster_id,
                "reason": "large duplicate verified via quick_hash_large",
            }
        ],
    })
    val = ai_bridge.import_ai_plan(plan_json, engine, findings)
    assert val.is_fully_safe, [r.to_dict() for r in val.rejected]
    assert val.safe_count == 1
    assert val.safe_actions[0]["verification_method"] == "quick_hash_large"
    assert val.safe_actions[0]["sha256"] == ""
    assert val.safe_actions[0]["quick_hash"] == large_c.quick_hash

    orch = Orchestrator(
        engine.db_path,
        app_dir=str(tmp_path / "app"),
        connected_provider=lambda: [drive_a],
    )
    enq = orch.enqueue_actions(val.safe_actions)
    assert len(enq["batch_ids"]) == 1

    with patch(
        "radar_core.orchestrator.compute_full_sha256",
        side_effect=AssertionError("full SHA-256 must not run for quick_hash_large quarantine"),
    ):
        res = orch.execute_batch(enq["batch_ids"][0])

    assert res["status"] == "completed", res
    assert res["completed_files"] == 1
    assert not dup_path.exists()
    assert master_path.exists()

    manifest_path = Path(res["manifest_path"])
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["moved_count"] == 1
    entry = manifest["entries"][0]
    assert entry["verification_method"] == "quick_hash_large"
    assert entry["sha256"] == ""
    assert entry["quick_hash"] == compute_quick_hash(str(master_path))
    assert entry["size"] == len(large_bytes)
    assert Path(entry["quarantine_path"]).is_file()

    # 1-click Undo restores the exact original file.
    undo = orch.undo_manifest(str(manifest_path))
    assert undo["restored_count"] == 1
    assert undo["errors"] == []
    assert dup_path.is_file()
    assert dup_path.read_bytes() == large_bytes


def test_quick_hash_quarantine_fails_closed_if_master_missing(tmp_path: Path):
    engine, drive_a, _root, _small_bytes, _large_bytes = _setup_mixed_size_fleet(tmp_path)
    findings = engine.analyze_fleet(
        online_drives=[drive_a],
        large_folder_threshold=10 ** 9,
        verification_mode="smart_hybrid",
        smart_sha_max_bytes=100 * 1024,
    )
    large_c = next(c for c in findings.clusters if c.master.name == "large.mov")
    dup_path = Path(large_c.duplicates[0].file.full_path)
    master_path = Path(large_c.master.full_path)

    plan_json = json.dumps({
        "schema_version": "1.0",
        "actions": [{"action": "QUARANTINE_DUPLICATES", "cluster_id": large_c.cluster_id}],
    })
    val = ai_bridge.import_ai_plan(plan_json, engine, findings)
    orch = Orchestrator(
        engine.db_path,
        app_dir=str(tmp_path / "app"),
        connected_provider=lambda: [drive_a],
    )
    enq = orch.enqueue_actions(val.safe_actions)

    # Remove master before execution -> orchestrator MUST refuse to quarantine duplicate.
    master_path.unlink()
    res = orch.execute_batch(enq["batch_ids"][0])
    assert res["status"] == "failed"
    assert dup_path.exists()


def test_settings_persistence_and_validation(tmp_path: Path):
    ctrl = DriveRadar.AppController(app_dir=str(tmp_path / "ctrl_app"))
    s = ctrl.get_settings()
    assert s["verification_mode"] == "smart_hybrid"
    assert s["smart_sha_max_mb"] == 500.0
    assert s["version"] == DriveRadar.APP_VERSION == "3.6.0"

    updated = ctrl.update_settings({"verification_mode": "quick_hash", "smart_sha_max_mb": 250})
    assert updated["verification_mode"] == "quick_hash"
    assert updated["smart_sha_max_mb"] == 250.0

    # Reload from SQLite.
    ctrl2 = DriveRadar.AppController(app_dir=str(tmp_path / "ctrl_app"))
    s2 = ctrl2.get_settings()
    assert s2["verification_mode"] == "quick_hash"
    assert s2["smart_sha_max_mb"] == 250.0

    with pytest.raises(ValueError):
        ctrl2.update_settings({"verification_mode": "bogus_mode"})
    with pytest.raises(ValueError):
        ctrl2.update_settings({"smart_sha_max_mb": 0})
    with pytest.raises(ValueError):
        ctrl2.update_settings({"smart_sha_max_mb": 100001})
