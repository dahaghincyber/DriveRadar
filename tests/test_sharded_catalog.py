# -*- coding: utf-8 -*-
"""Comprehensive tests for DriveRadar v3.5.0 Per-Drive Sharded SQLite Catalogs."""

import io
import json
import sqlite3
from pathlib import Path

import DriveRadar
from conftest import make_drive, write_file
from radar_core.radar_engine import CatalogDB, IndexedFile, RadarEngine


def _make_handler(ctrl, path="/api/db/stats", method="GET", body=None):
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    Handler = DriveRadar.make_handler(ctrl)
    h = Handler.__new__(Handler)
    h.rfile = io.BytesIO(raw_body)
    h.wfile = io.BytesIO()
    h.headers = {"Content-Length": str(len(raw_body))}
    h.path = path
    h.command = method
    h.requestline = f"{method} {path} HTTP/1.1"
    h.request_version = "HTTP/1.1"
    h.close_connection = True
    h.protocol_version = "HTTP/1.1"
    h.log_message = lambda *args: None
    return h


def _read_json(handler):
    raw = handler.wfile.getvalue()
    _, _, body = raw.partition(b"\r\n\r\n")
    return json.loads(body.decode("utf-8"))


def test_two_drives_create_separate_shards_and_fleet_db_without_tree_json(tmp_path):
    """Scanning two drives creates two Catalog_*.db shards plus driveradar_fleet.db."""
    app_dir = tmp_path / "app"
    drive_a = make_drive(tmp_path, "DriveA", "AA110001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB220002", "Archive B")
    write_file(Path(drive_a.mount_point), "Rush/a.mp4", b"aaa-" * 500)
    write_file(Path(drive_b.mount_point), "Projects/b.mp4", b"bbb-" * 500)

    engine = RadarEngine(str(app_dir))
    engine.index_drive(drive_a.mount_point, drive_info=drive_a)
    engine.index_drive(drive_b.mount_point, drive_info=drive_b)

    fleet_db = app_dir / "driveradar_fleet.db"
    catalogs_dir = app_dir / "catalogs"
    assert fleet_db.is_file()
    assert catalogs_dir.is_dir()

    shard_a = catalogs_dir / "Catalog_Archive_A_AA11-0001.db"
    shard_b = catalogs_dir / "Catalog_Archive_B_BB22-0002.db"
    assert shard_a.is_file()
    assert shard_b.is_file()
    assert len(list(catalogs_dir.glob("Catalog_*.db"))) == 2

    # Central fleet DB holds only lightweight tables (no files/folders/drives).
    conn = sqlite3.connect(str(fleet_db))
    try:
        fleet_tables = {
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "settings" in fleet_tables
        assert "scan_history" in fleet_tables
        assert "files" not in fleet_tables
        assert "folders" not in fleet_tables
        assert "drives" not in fleet_tables
        jm = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
        assert jm == "wal"
    finally:
        conn.close()

    # Each shard omits redundant tree_json column and holds only its own drive.
    for sp, expected_serial in ((shard_a, "AA110001"), (shard_b, "BB220002")):
        sconn = sqlite3.connect(str(sp))
        try:
            cols = {r[1] for r in sconn.execute("PRAGMA table_info(drives)").fetchall()}
            assert "tree_json" not in cols
            assert "tree_map" in cols
            serials = [r[0] for r in sconn.execute("SELECT volume_serial FROM drives").fetchall()]
            assert serials == [expected_serial]
            file_serials = {r[0] for r in sconn.execute("SELECT DISTINCT volume_serial FROM files").fetchall()}
            assert file_serials == {expected_serial}
        finally:
            sconn.close()


def test_cross_drive_duplicate_detection_across_shards(tmp_path):
    """analyze_fleet detects verified exact duplicates spanning two separate drive shards."""
    app_dir = tmp_path / "app"
    drive_a = make_drive(tmp_path, "DriveA", "CA000001", "Master Drive")
    drive_b = make_drive(tmp_path, "DriveB", "CB000002", "Backup Drive")
    shared_payload = b"shared-master-clip-bytes-" * 1024
    write_file(Path(drive_a.mount_point), "Rush/shared.mp4", shared_payload)
    write_file(Path(drive_b.mount_point), "Old/shared_copy.mp4", shared_payload)
    write_file(Path(drive_b.mount_point), "OnlyB/unique.mp4", b"unique-b-bytes-" * 200)

    engine = RadarEngine(str(app_dir))
    engine.index_drive(drive_a.mount_point, drive_info=drive_a)
    engine.index_drive(drive_b.mount_point, drive_info=drive_b)

    findings = engine.analyze_fleet(online_drives=[drive_a, drive_b], verify_sha=True)
    assert len(findings.clusters) == 1
    cluster = findings.clusters[0]
    assert cluster.verified is True
    assert cluster.master.volume_serial == "CA000001"
    assert len(cluster.duplicates) == 1
    assert cluster.duplicates[0].file.volume_serial == "CB000002"
    assert cluster.duplicates[0].file.full_sha256 == cluster.master.full_sha256

    # Confirm both shards were updated independently (no file_id collision between shards).
    files_a = engine.catalog.get_files("CA000001")
    files_b = engine.catalog.get_files("CB000002")
    assert all(f.full_sha256 == cluster.sha256 for f in files_a)
    by_name_b = {f.name: f for f in files_b}
    assert by_name_b["shared_copy.mp4"].full_sha256 == cluster.sha256
    assert by_name_b["unique.mp4"].full_sha256 == ""


def test_delete_drive_catalog_endpoint_removes_only_target_shard(tmp_path, monkeypatch):
    """POST /api/drives/delete-catalog removes only the requested shard and refreshes findings."""
    app_dir = tmp_path / "app"
    drive_a = make_drive(tmp_path, "DriveA", "DA000001", "Heavy C")
    drive_b = make_drive(tmp_path, "DriveB", "DB000002", "Archive H6")
    shared = b"dup-bytes-" * 500
    write_file(Path(drive_a.mount_point), "Users/clip.mp4", shared)
    write_file(Path(drive_b.mount_point), "Rush/clip.mp4", shared)

    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive_a, drive_b])
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    ctrl.engine.index_drive(drive_a.mount_point, drive_info=drive_a)
    ctrl.engine.index_drive(drive_b.mount_point, drive_info=drive_b)
    ctrl.orchestrator.record_scan("DA000001", display_name="Heavy C", label="Heavy C")
    ctrl.orchestrator.record_scan("DB000002", display_name="Archive H6", label="Archive H6")
    ctrl._analyze_now(verify_sha=True)
    assert len(ctrl.findings.clusters) == 1

    shard_a = app_dir / "catalogs" / "Catalog_Heavy_C_DA00-0001.db"
    shard_b = app_dir / "catalogs" / "Catalog_Archive_H6_DB00-0002.db"
    assert shard_a.is_file()
    assert shard_b.is_file()

    # Check drive payload exposes db_info fields.
    payload = ctrl.build_drives_payload([drive_a, drive_b])
    cards = {c["volume_serial"]: c for c in payload["drives"]}
    assert cards["DA000001"]["db_filename"] == shard_a.name
    assert cards["DA000001"]["db_size_bytes"] > 0
    assert cards["DA000001"]["db_size_fmt"]

    # Check GET /api/db/stats sorted descending.
    h_stats = _make_handler(ctrl, "/api/db/stats", "GET")
    h_stats.do_GET()
    stats = _read_json(h_stats)
    assert stats["catalog_count"] == 2
    assert stats["fleet_db_size_bytes"] > 0
    assert stats["catalogs_total_bytes"] > 0
    assert len(stats["drives"]) == 2
    assert stats["drives"][0]["db_size_bytes"] >= stats["drives"][1]["db_size_bytes"]

    # Delete Drive A's catalog via API.
    h_del = _make_handler(
        ctrl,
        "/api/drives/delete-catalog",
        "POST",
        {"volume_serial": "DA000001"},
    )
    h_del.do_POST()
    res = _read_json(h_del)
    assert res["ok"] is True
    assert res["deleted"] is True

    assert not shard_a.exists()
    assert not (Path(str(shard_a) + "-wal")).exists()
    assert not (Path(str(shard_a) + "-shm")).exists()
    assert shard_b.is_file()
    assert [d["volume_serial"] for d in ctrl.catalog.list_drives()] == ["DB000002"]
    assert ctrl.findings is not None
    assert len(ctrl.findings.clusters) == 0

    # Test POST /api/db/vacuum succeeds and reports before/after sizes.
    h_vac = _make_handler(ctrl, "/api/db/vacuum", "POST", {})
    h_vac.do_POST()
    vac = _read_json(h_vac)
    assert vac["ok"] is True
    assert vac["compacted_files"] >= 2
    assert "before_bytes" in vac and "after_bytes" in vac


def test_rename_drive_shard_never_orphans_catalog(tmp_path, monkeypatch):
    """Renaming a drive via /api/fleet/register renames its shard safely without losing files."""
    app_dir = tmp_path / "app"
    drive = make_drive(tmp_path, "DriveR", "RN123456", "Old Label")
    write_file(Path(drive.mount_point), "Rush/clip.mp4", b"data-" * 100)
    monkeypatch.setattr(DriveRadar.drive_identity, "list_drives", lambda: [drive])

    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    ctrl.engine.index_drive(drive.mount_point, drive_info=drive)
    ctrl.orchestrator.record_scan("RN123456", display_name="Old Label", label="Old Label")

    old_shard = app_dir / "catalogs" / "Catalog_Old_Label_RN12-3456.db"
    assert old_shard.is_file()

    h = _make_handler(
        ctrl,
        "/api/fleet/register",
        "POST",
        {"display_name": "New Nickname", "volume_serial": "RN123456"},
    )
    h.do_POST()
    assert _read_json(h)["ok"] is True

    new_shard = app_dir / "catalogs" / "Catalog_New_Nickname_RN12-3456.db"
    assert new_shard.is_file()
    assert not old_shard.exists()
    assert len(ctrl.catalog.get_files("RN123456")) == 1


def test_legacy_catalog_auto_migrates_to_sharded_layout(tmp_path):
    """Legacy driveradar_catalog.db auto-migrates into driveradar_fleet.db + catalogs/*.db and .bak."""
    app_dir = tmp_path / "legacy_app"
    app_dir.mkdir(parents=True, exist_ok=True)
    legacy_path = app_dir / "driveradar_catalog.db"

    conn = sqlite3.connect(str(legacy_path))
    try:
        conn.executescript(
            """
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT DEFAULT '');
            CREATE TABLE fleet_drives (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL UNIQUE,
                volume_serial TEXT UNIQUE,
                label TEXT DEFAULT '',
                total_bytes INTEGER DEFAULT 0,
                free_bytes INTEGER DEFAULT 0,
                mapped_at TEXT DEFAULT '',
                last_seen_at TEXT DEFAULT '',
                last_scan_at TEXT DEFAULT '',
                file_count INTEGER DEFAULT 0,
                total_indexed_bytes INTEGER DEFAULT 0
            );
            CREATE TABLE scan_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                volume_serial TEXT NOT NULL,
                display_name TEXT DEFAULT '',
                label TEXT DEFAULT '',
                drive_type TEXT DEFAULT '',
                used_bytes INTEGER DEFAULT 0,
                file_count INTEGER DEFAULT 0,
                folder_count INTEGER DEFAULT 0,
                duration_sec REAL DEFAULT 0.0,
                files_per_sec REAL DEFAULT 0.0,
                mb_per_sec REAL DEFAULT 0.0,
                timed_out INTEGER DEFAULT 0,
                scanned_at TEXT DEFAULT ''
            );
            CREATE TABLE batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phase TEXT NOT NULL DEFAULT 'A',
                batch_type TEXT NOT NULL DEFAULT 'single',
                required_serials TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT DEFAULT '',
                started_at TEXT DEFAULT '',
                completed_at TEXT DEFAULT '',
                manifest_path TEXT DEFAULT '',
                last_error TEXT DEFAULT ''
            );
            CREATE TABLE operations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                result TEXT NOT NULL DEFAULT '{}',
                error TEXT DEFAULT '',
                quarantine_timestamp TEXT DEFAULT '',
                expanded INTEGER DEFAULT 0,
                created_at TEXT DEFAULT '',
                completed_at TEXT DEFAULT ''
            );
            CREATE TABLE operation_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                op_id INTEGER NOT NULL,
                seq INTEGER DEFAULT 0,
                source_drive TEXT DEFAULT '',
                source_rel TEXT DEFAULT '',
                source_path TEXT DEFAULT '',
                dest_drive TEXT DEFAULT '',
                dest_rel TEXT DEFAULT '',
                dest_path TEXT DEFAULT '',
                quarantine_path TEXT DEFAULT '',
                size INTEGER DEFAULT 0,
                expected_sha256 TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                copy_done INTEGER DEFAULT 0,
                verify_done INTEGER DEFAULT 0,
                quarantine_done INTEGER DEFAULT 0,
                error TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            );
            CREATE TABLE drives (
                volume_serial TEXT PRIMARY KEY,
                label TEXT DEFAULT '',
                mount_point TEXT DEFAULT '',
                root_path TEXT DEFAULT '',
                total_bytes INTEGER DEFAULT 0,
                free_bytes INTEGER DEFAULT 0,
                filesystem TEXT DEFAULT '',
                drive_type TEXT DEFAULT '',
                file_count INTEGER DEFAULT 0,
                total_indexed_bytes INTEGER DEFAULT 0,
                quick_hashed_count INTEGER DEFAULT 0,
                full_sha_count INTEGER DEFAULT 0,
                last_scan_at TEXT DEFAULT '',
                tree_json TEXT DEFAULT '',
                tree_map TEXT DEFAULT '',
                scan_errors TEXT DEFAULT '[]'
            );
            CREATE TABLE files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                volume_serial TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                full_path TEXT DEFAULT '',
                name TEXT DEFAULT '',
                ext TEXT DEFAULT '',
                size INTEGER DEFAULT 0,
                mtime REAL DEFAULT 0,
                quick_hash TEXT DEFAULT '',
                full_sha256 TEXT DEFAULT '',
                indexed_at TEXT DEFAULT '',
                UNIQUE(volume_serial, rel_path)
            );
            CREATE TABLE folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                volume_serial TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                name TEXT DEFAULT '',
                size INTEGER DEFAULT 0,
                file_count INTEGER DEFAULT 0,
                depth INTEGER DEFAULT 0,
                edit_date TEXT DEFAULT '',
                media_date TEXT DEFAULT '',
                name_date TEXT DEFAULT '',
                fallback_date TEXT DEFAULT '',
                folded INTEGER DEFAULT 0,
                UNIQUE(volume_serial, rel_path)
            );
            """
        )
        conn.execute("INSERT INTO settings(key, value) VALUES('language', 'en')")
        conn.execute(
            "INSERT INTO fleet_drives(display_name, volume_serial, label, file_count) VALUES('Legacy One', '1111AAAA', 'Legacy One', 1)"
        )
        conn.execute(
            "INSERT INTO scan_history(volume_serial, display_name, duration_sec) VALUES('1111AAAA', 'Legacy One', 12.5)"
        )
        conn.execute(
            "INSERT INTO batches(phase, batch_type, required_serials, status) VALUES('A', 'single', '[\"1111AAAA\"]', 'pending')"
        )
        huge_tree_json = '{"name":"root","huge":"' + ("x" * 20000) + '"}'
        conn.execute(
            """
            INSERT INTO drives(volume_serial, label, file_count, total_indexed_bytes, tree_json, tree_map)
            VALUES('1111AAAA', 'Legacy One', 1, 4096, ?, '└── [1403/01/01] (4.00 KB) Rush')
            """,
            (huge_tree_json,),
        )
        conn.execute(
            """
            INSERT INTO drives(volume_serial, label, file_count, total_indexed_bytes, tree_json, tree_map)
            VALUES('2222BBBB', 'Legacy Two', 1, 4096, ?, '└── [1403/01/01] (4.00 KB) Backup')
            """,
            (huge_tree_json,),
        )
        conn.execute(
            """
            INSERT INTO files(volume_serial, rel_path, full_path, name, ext, size, quick_hash, full_sha256)
            VALUES('1111AAAA', 'Rush/a.mp4', 'D:\\Rush\\a.mp4', 'a.mp4', '.mp4', 4096, 'qh1', 'sha1')
            """
        )
        conn.execute(
            """
            INSERT INTO files(volume_serial, rel_path, full_path, name, ext, size, quick_hash, full_sha256)
            VALUES('2222BBBB', 'Backup/a.mp4', 'E:\\Backup\\a.mp4', 'a.mp4', '.mp4', 4096, 'qh1', 'sha1')
            """
        )
        conn.execute(
            """
            INSERT INTO folders(volume_serial, rel_path, name, size, file_count, depth)
            VALUES('1111AAAA', 'Rush', 'Rush', 4096, 1, 1)
            """
        )
        conn.commit()
    finally:
        conn.close()

    # Booting AppController triggers automatic migration.
    ctrl = DriveRadar.AppController(app_dir=str(app_dir))
    assert not legacy_path.exists()
    assert (app_dir / "driveradar_catalog.db.migrated.bak").is_file()
    assert (app_dir / "driveradar_fleet.db").is_file()

    shards = sorted((app_dir / "catalogs").glob("Catalog_*.db"))
    assert len(shards) == 2
    assert (app_dir / "catalogs" / "Catalog_Legacy_One_1111-AAAA.db").is_file()
    assert (app_dir / "catalogs" / "Catalog_Legacy_Two_2222-BBBB.db").is_file()

    assert ctrl.catalog.get_setting("language") == "en"
    assert len(ctrl.catalog.get_scan_history()) == 1
    assert len(ctrl.orchestrator.get_fleet()) == 1
    assert len(ctrl.orchestrator.get_batches(connected=[])) == 1
    assert len(ctrl.catalog.get_files("1111AAAA")) == 1
    assert len(ctrl.catalog.get_files("2222BBBB")) == 1
    assert len(ctrl.catalog.get_folders("1111AAAA")) == 1
    assert "Rush" in ctrl.catalog.get_tree_map("1111AAAA")

    # Cross-drive cached duplicate cluster restored immediately on startup!
    assert ctrl.findings is not None
    assert len(ctrl.findings.clusters) == 1
    assert ctrl.findings.clusters[0].sha256 == "sha1"
