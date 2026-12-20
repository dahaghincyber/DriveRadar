# -*- coding: utf-8 -*-
import os
import shutil
from datetime import datetime
from pathlib import Path

from conftest import make_drive, write_file
from radar_core.radar_engine import (
    RadarEngine,
    compute_full_sha256,
    compute_quick_hash,
    is_collect_path,
)


def test_single_drive_duplicate_detection_and_single_pass_index(tmp_path):
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    root = Path(drive.mount_point)
    content = b"video-content-1234" * 300
    write_file(root, "Rush/clip.mp4", content, datetime(2021, 1, 1, 12, 0, 0))
    write_file(root, "Old/clip_copy.mp4", content, datetime(2022, 1, 1, 12, 0, 0))

    result = engine.index_drive(str(root), calendar="gregorian", drive_info=drive)
    assert result["cancelled"] is False
    assert result["volume_serial"] == "AA000001"
    assert result["file_count"] == 2
    assert result["quick_hashed_count"] == 2
    # Same single indexing call produced the tree map.
    assert "Rush" in result["tree_map"]
    assert "Old" in result["tree_map"]
    assert "──" in result["tree_map"]

    indexed = engine.catalog.get_files("AA000001")
    assert len(indexed) == 2
    assert all(f.quick_hash and len(f.quick_hash) == 64 for f in indexed)
    assert all(f.full_sha256 == "" for f in indexed)

    findings = engine.analyze_fleet(online_drives=[drive], large_folder_threshold=10 ** 9)
    assert len(findings.clusters) == 1
    cluster = findings.clusters[0]
    assert cluster.verified is True
    assert cluster.verification == "full_sha256"
    assert cluster.size == len(content)
    assert cluster.master.rel_path == "Rush/clip.mp4"
    assert len(cluster.duplicates) == 1
    dup = cluster.duplicates[0]
    assert dup.file.rel_path == "Old/clip_copy.mp4"
    assert dup.can_quarantine is True
    assert cluster.reclaimable_bytes == len(content)
    assert len(cluster.sha256) == 64
    assert cluster.sha256 == compute_full_sha256(str(root / "Rush" / "clip.mp4"))
    # Verification hashes are persisted back into SQLite.
    refreshed = engine.catalog.get_files("AA000001")
    assert all(f.full_sha256 == cluster.sha256 for f in refreshed)
    # Serializable payload for the UI.
    payload = findings.to_dict()
    assert payload["stats"]["duplicate_clusters"] == 1
    assert payload["clusters"][0]["master"]["rel_path"] == "Rush/clip.mp4"


def test_cross_drive_duplicate_master_cleanup_heuristics(tmp_path):
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    content = b"cross-drive-content" * 400
    write_file(Path(drive_a.mount_point), "Rush/clip.mp4", content, datetime(2020, 1, 1, 12, 0, 0))
    write_file(Path(drive_b.mount_point), "Copied_/clip.mp4", content, datetime(2023, 1, 1, 12, 0, 0))
    engine.index_drive(drive_a.mount_point, calendar="gregorian", drive_info=drive_a)
    engine.index_drive(drive_b.mount_point, calendar="gregorian", drive_info=drive_b)

    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b], large_folder_threshold=10 ** 9
    )
    assert len(findings.clusters) == 1
    cluster = findings.clusters[0]
    assert cluster.master.volume_serial == "AA000001"
    assert cluster.master.rel_path == "Rush/clip.mp4"
    assert len(cluster.duplicates) == 1
    dup = cluster.duplicates[0]
    assert dup.file.volume_serial == "BB000002"
    assert dup.file.rel_path == "Copied_/clip.mp4"
    assert dup.is_collect is True
    assert dup.can_quarantine is True
    assert "cleanup" in dup.reason.lower() or "master" in dup.reason.lower()
    assert is_collect_path("Copied_/clip.mp4") is True
    assert is_collect_path("Rush/clip.mp4") is False


def test_offline_cached_full_sha_vs_unverified_candidate(tmp_path):
    app_dir = tmp_path / "app_offline"
    engine = RadarEngine(str(app_dir))
    drive = make_drive(tmp_path, "DriveOffline", "CC000003", "Offline Drive")
    root = Path(drive.mount_point)
    content = b"offline-content" * 500
    write_file(root, "A/clip.mp4", content)
    write_file(root, "B/clip.mp4", content)
    res = engine.index_drive(
        str(root), calendar="gregorian", drive_info=drive, compute_full=True
    )
    assert res["full_sha_count"] == 2
    shutil.rmtree(root)
    findings = engine.analyze_fleet(online_drives=[], large_folder_threshold=10 ** 9)
    assert len(findings.clusters) == 1
    assert findings.clusters[0].verified is True
    assert findings.unverified_clusters == []

    # Without cached full SHA-256, an offline quick-hash match must not be actionable.
    engine2 = RadarEngine(str(tmp_path / "app_offline2"))
    drive2 = make_drive(tmp_path, "DriveNoSha", "DD000004", "No SHA Drive")
    root2 = Path(drive2.mount_point)
    write_file(root2, "A/clip.mp4", content)
    write_file(root2, "B/clip.mp4", content)
    engine2.index_drive(str(root2), calendar="gregorian", drive_info=drive2, compute_full=False)
    shutil.rmtree(root2)
    findings2 = engine2.analyze_fleet(online_drives=[], large_folder_threshold=10 ** 9)
    assert findings2.clusters == []
    assert len(findings2.unverified_clusters) == 1
    assert len(findings2.unverified_clusters[0].files) == 2
    assert findings2.unverified_clusters[0].reason == "full_sha256_verification_required"


def test_camera_filename_collision_same_size_different_bytes(tmp_path):
    engine = RadarEngine(str(tmp_path / "app_cam"))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    write_file(Path(drive_a.mount_point), "Rush/C0001.MP4", b"A" * 8192)
    write_file(Path(drive_b.mount_point), "Rush/C0001.MP4", b"B" * 8192)
    engine.index_drive(drive_a.mount_point, calendar="gregorian", drive_info=drive_a)
    engine.index_drive(drive_b.mount_point, calendar="gregorian", drive_info=drive_b)

    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b], large_folder_threshold=10 ** 9
    )
    assert findings.clusters == []
    assert len(findings.suspected_collisions) == 1
    coll = findings.suspected_collisions[0]
    assert coll.filename == "C0001.MP4"
    assert coll.same_size is True
    assert coll.category == "camera_collision"
    assert coll.read_only is True
    assert coll.master_file.size == coll.other_file.size == 8192
    assert coll.master_file.full_path != coll.other_file.full_path
    assert "collision" in coll.diagnosis.lower()


def test_fleet_auto_radar_categories(fleet_env):
    findings = fleet_env["findings"]
    assert len(findings.clusters) == 2
    assert all(c.verified for c in findings.clusters)
    assert findings.reclaimable_bytes == 20000 + 9000

    clip_cluster = next(
        c for c in findings.clusters
        if any(d.file.rel_path == "Copied_/clip.mp4" for d in c.duplicates)
    )
    assert clip_cluster.master.rel_path == "Rush/clip.mp4"
    dup = clip_cluster.duplicates[0]
    assert dup.file.rel_path == "Copied_/clip.mp4"
    assert dup.is_collect is True
    assert dup.can_quarantine is True

    collect_dup_cluster = next(
        c for c in findings.clusters
        if any(d.file.rel_path == "Collect/Scene1.mp4" for d in c.duplicates)
    )
    assert collect_dup_cluster.master.rel_path == "Rush/Scene1.mp4"

    # Unique music inside Collect is surfaced and protected; collision clips are excluded.
    assert len(findings.unique_collect_assets) == 1
    asset = findings.unique_collect_assets[0]
    assert asset.file.rel_path == "Collect/music.wav"
    assert asset.file.volume_serial == "BB000002"
    assert asset.protected is True
    assert asset.reason == "unique_asset_in_collect"

    # Premiere trim suspect: Collect copy is smaller; larger Rush file is master.
    assert len(findings.suspected_collisions) == 1
    coll = findings.suspected_collisions[0]
    assert coll.filename == "C0001.MP4"
    assert coll.category == "premiere_trim_suspect"
    assert coll.read_only is True
    assert coll.master_file.rel_path == "Rush/C0001.MP4"
    assert coll.master_file.size == 10000
    assert coll.other_file.rel_path == "Collect/C0001.MP4"
    assert coll.other_file.size == 4000
    assert coll.size_ratio_pct == 40.0
    assert coll.same_size is False

    # Single-copy high-risk folder with zero backup elsewhere.
    assert len(findings.single_copy_folders) == 1
    risk = findings.single_copy_folders[0]
    assert risk.rel_path == "Archive_Big"
    assert risk.volume_serial == "AA000001"
    assert risk.size == 9600
    assert risk.backup_pct == 0.0
    assert risk.risk == "zero_backup"
    assert findings.unverified_clusters == []


def test_single_copy_folder_backup_clears_risk_and_nested_folders(tmp_path):
    engine = RadarEngine(str(tmp_path / "app_risk"))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)
    big = b"big-video-" * 600
    nested = b"nested-audio-" * 300
    write_file(a, "Archive_Big/video.mp4", big)
    write_file(a, "Archive_Big/Sub/more.wav", nested)
    write_file(b, "Other/other.bin", b"other" * 100)
    engine.index_drive(drive_a.mount_point, calendar="gregorian", drive_info=drive_a)
    engine.index_drive(drive_b.mount_point, calendar="gregorian", drive_info=drive_b)

    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b], large_folder_threshold=3000
    )
    assert [f.rel_path for f in findings.single_copy_folders] == ["Archive_Big"]
    assert findings.single_copy_folders[0].size == len(big) + len(nested)
    assert findings.single_copy_folders[0].file_count == 2

    # Copy the folder to the second drive, re-index, and verify zero-backup flag clears.
    write_file(b, "Backup_Big/video.mp4", big)
    write_file(b, "Backup_Big/Sub/more.wav", nested)
    engine.index_drive(drive_b.mount_point, calendar="gregorian", drive_info=drive_b)
    findings2 = engine.analyze_fleet(
        online_drives=[drive_a, drive_b], large_folder_threshold=3000
    )
    assert findings2.single_copy_folders == []


def test_quick_hash_detects_head_mid_tail_changes(tmp_path):
    p1 = tmp_path / "a.bin"
    p2 = tmp_path / "b.bin"
    size = 300 * 1024  # larger than 3 x 64KB, exercises head/mid/tail sampling
    base = bytearray(b"\x00" * size)
    p1.write_bytes(bytes(base))
    base[size // 2] = 0xFF
    p2.write_bytes(bytes(base))
    assert compute_quick_hash(str(p1)) != compute_quick_hash(str(p2))
    p2.write_bytes(p1.read_bytes())
    assert compute_quick_hash(str(p1)) == compute_quick_hash(str(p2))
