# -*- coding: utf-8 -*-
"""Regression test: AppController.__init__ must never run blocking SHA-256 hashing."""

import time
from pathlib import Path

import DriveRadar
from conftest import make_drive, write_file
from radar_core.radar_engine import CatalogDB, IndexedFile, RadarEngine, compute_quick_hash


def _seed_catalog(tmp_path: Path):
    """Create a populated SQLite catalog with cached and unverified files."""
    app_dir = tmp_path / "app"
    app_dir.mkdir(parents=True, exist_ok=True)
    drive = make_drive(tmp_path, "BigDrive", "BD000001", "Big Drive")
    root = Path(drive.mount_point)

    # Pair 1: unverified duplicate candidates (same size + quick hash, no full_sha256).
    payload_unv = b"unverified-duplicate-payload-" * 64
    p_u1 = write_file(root, "Archive/clip_a.mp4", payload_unv)
    p_u2 = write_file(root, "Copied_Project/clip_a_copy.mp4", payload_unv)
    qh_unv = compute_quick_hash(str(p_u1))

    # Pair 2: already-verified duplicate pair (cached full_sha256).
    payload_ver = b"already-verified-payload-" * 64
    p_v1 = write_file(root, "Rush/master.mov", payload_ver)
    p_v2 = write_file(root, "Collect/master_dup.mov", payload_ver)
    qh_ver = compute_quick_hash(str(p_v1))
    cached_sha = "a" * 64

    # Unique asset inside Collect folder.
    payload_uniq = b"unique-collect-asset-" * 32
    p_uniq = write_file(root, "Collect/only_here.mov", payload_uniq)
    qh_uniq = compute_quick_hash(str(p_uniq))

    db_path = str(app_dir / "driveradar_catalog.db")
    catalog = CatalogDB(db_path)
    files = [
        IndexedFile("BD000001", "Archive/clip_a.mp4", str(p_u1), "clip_a.mp4", ".mp4", len(payload_unv), 100.0, qh_unv, ""),
        IndexedFile("BD000001", "Copied_Project/clip_a_copy.mp4", str(p_u2), "clip_a_copy.mp4", ".mp4", len(payload_unv), 100.0, qh_unv, ""),
        IndexedFile("BD000001", "Rush/master.mov", str(p_v1), "master.mov", ".mov", len(payload_ver), 100.0, qh_ver, cached_sha),
        IndexedFile("BD000001", "Collect/master_dup.mov", str(p_v2), "master_dup.mov", ".mov", len(payload_ver), 100.0, qh_ver, cached_sha),
        IndexedFile("BD000001", "Collect/only_here.mov", str(p_uniq), "only_here.mov", ".mov", len(payload_uniq), 100.0, qh_uniq, ""),
    ]
    catalog.replace_drive_index(
        {
            "volume_serial": "BD000001",
            "label": "Big Drive",
            "mount_point": str(root),
            "root_path": str(root),
            "total_bytes": 1000 * 1024 * 1024,
            "free_bytes": 500 * 1024 * 1024,
            "filesystem": "NTFS",
            "drive_type": "fixed",
            "file_count": len(files),
            "total_indexed_bytes": sum(f.size for f in files),
            "quick_hashed_count": len(files),
            "full_sha_count": 2,
        },
        files,
        [],
    )
    return app_dir, drive


def test_app_controller_init_restores_findings_without_sha256_disk_reads(tmp_path, monkeypatch):
    """AppController.__init__ restores cached findings immediately with zero SHA-256 reads."""
    app_dir, _drive = _seed_catalog(tmp_path)

    sha_calls = []

    def forbid_sha(*args, **kwargs):
        sha_calls.append(args)
        raise AssertionError("compute_full_sha256 must not run during AppController.__init__()")

    def forbid_list_drives(*args, **kwargs):
        raise AssertionError("drive_identity.list_drives must not run during AppController.__init__()")

    monkeypatch.setattr("radar_core.radar_engine.compute_full_sha256", forbid_sha)
    monkeypatch.setattr("radar_core.radar_engine.drive_identity.list_drives", forbid_list_drives)

    t0 = time.perf_counter()
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    elapsed = time.perf_counter() - t0

    assert elapsed < 1.0
    assert sha_calls == []
    assert ctrl.findings is not None
    assert ctrl.findings.file_count == 5
    # Cached verified duplicate pair restored immediately.
    assert len(ctrl.findings.clusters) == 1
    assert ctrl.findings.clusters[0].sha256 == "a" * 64
    # Unverified candidates stay unverified without touching disk.
    assert len(ctrl.findings.unverified_clusters) == 1
    assert ctrl.findings.unverified_clusters[0].reason == "full_sha256_verification_required"
    # Unique collect asset restored immediately.
    assert len(ctrl.findings.unique_collect_assets) == 1
    assert ctrl.findings.unique_collect_assets[0].file.name == "only_here.mov"


def test_analyze_fleet_default_still_verifies_sha256(tmp_path):
    """Default analyze_fleet(verify_sha=True) still runs full SHA-256 verification."""
    app_dir, drive = _seed_catalog(tmp_path)
    engine = RadarEngine(str(app_dir))
    findings = engine.analyze_fleet(online_drives=[drive])
    assert len(findings.clusters) == 2
    assert findings.unverified_clusters == []
