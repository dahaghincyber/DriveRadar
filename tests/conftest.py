# -*- coding: utf-8 -*-
import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from radar_core.drive_identity import DriveInfo
from radar_core.radar_engine import RadarEngine


def make_drive(base: Path, name: str, serial: str, label: str) -> DriveInfo:
    path = base / name
    path.mkdir(parents=True, exist_ok=True)
    total = 2 * 1024 * 1024 * 1024 * 1024
    return DriveInfo(
        volume_serial=serial,
        label=label,
        mount_point=str(path),
        total_bytes=total,
        free_bytes=total // 2,
        filesystem="NTFS",
        drive_type="removable",
        is_online=True,
    )


def write_file(base: Path, rel: str, content: bytes, mtime=None) -> Path:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.write(content)
    if mtime is not None:
        ts = mtime.timestamp() if isinstance(mtime, datetime) else float(mtime)
        os.utime(p, (ts, ts))
    return p


def write_bytes(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    return path


@pytest.fixture
def fleet_env(tmp_path):
    """Two indexed drives with every Auto-Radar category represented."""
    app_dir = tmp_path / "app"
    engine = RadarEngine(str(app_dir))
    drive_a = make_drive(tmp_path, "DriveA", "AA000001", "Archive A")
    drive_b = make_drive(tmp_path, "DriveB", "BB000002", "Archive B")
    a = Path(drive_a.mount_point)
    b = Path(drive_b.mount_point)

    clip = b"clip-data-" * 2000
    scene = b"scene-" * 1500
    rush_cam = b"R" * 10000
    collect_cam = b"C" * 4000
    music = b"music-unique-" * 900
    archive_big = b"archive-big-" * 800

    write_file(a, "Rush/clip.mp4", clip, datetime(2021, 1, 1, 12, 0, 0))
    write_file(a, "Rush/Scene1.mp4", scene, datetime(2021, 1, 2, 12, 0, 0))
    write_file(a, "Rush/C0001.MP4", rush_cam, datetime(2021, 1, 3, 12, 0, 0))
    write_file(a, "Archive_Big/video.mp4", archive_big, datetime(2021, 2, 1, 12, 0, 0))

    write_file(b, "Copied_/clip.mp4", clip, datetime(2022, 1, 1, 12, 0, 0))
    write_file(b, "Collect/Scene1.mp4", scene, datetime(2022, 1, 2, 12, 0, 0))
    write_file(b, "Collect/music.wav", music, datetime(2022, 1, 3, 12, 0, 0))
    write_file(b, "Collect/C0001.MP4", collect_cam, datetime(2022, 1, 4, 12, 0, 0))

    engine.index_drive(str(a), calendar="gregorian", drive_info=drive_a)
    engine.index_drive(str(b), calendar="gregorian", drive_info=drive_b)
    findings = engine.analyze_fleet(
        online_drives=[drive_a, drive_b],
        large_folder_threshold=5000,
    )
    return {
        "engine": engine,
        "findings": findings,
        "drive_a": drive_a,
        "drive_b": drive_b,
        "a": a,
        "b": b,
        "app_dir": app_dir,
    }
