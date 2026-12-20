# -*- coding: utf-8 -*-
import os
from datetime import datetime

import pytest

from radar_core import mapper
from conftest import write_file


def _find_node(root, name):
    stack = [root]
    while stack:
        node = stack.pop()
        if node.name == name:
            return node
        stack.extend(node.children)
    return None


def test_jalali_gregorian_conversion_and_formatting():
    assert mapper.jalali_to_gregorian(1403, 1, 1) == (2024, 3, 20)
    assert mapper.gregorian_to_jalali(2024, 3, 20) == (1403, 1, 1)
    assert mapper.jalali_to_gregorian(1402, 1, 1) == (2023, 3, 21)
    assert mapper.gregorian_to_jalali(2023, 3, 21) == (1402, 1, 1)
    # Round trip across the supported Shamsi range.
    for jy in range(1390, 1410):
        for jm, jd in ((1, 1), (6, 31), (12, 29)):
            gy, gm, gd = mapper.jalali_to_gregorian(jy, jm, jd)
            assert mapper.gregorian_to_jalali(gy, gm, gd) == (jy, jm, jd)
    with pytest.raises(ValueError):
        mapper.jalali_to_gregorian(1402, 12, 30)
    assert mapper.format_date(datetime(2024, 3, 20), "shamsi") == "1403/01/01"
    assert mapper.format_date(datetime(2024, 3, 20), "gregorian") == "2024/03/20"
    assert mapper.format_date(None, "shamsi") == "----/--/--"


def test_extract_date_from_name_shamsi_and_gregorian():
    assert mapper.extract_date_from_name("Project_1402_02_15") == datetime(2023, 5, 5)
    assert mapper.extract_date_from_name("Archive 1403-01-01") == datetime(2024, 3, 20)
    assert mapper.extract_date_from_name("2023.07.04") == datetime(2023, 7, 4)
    assert mapper.extract_date_from_name("20240215") == datetime(2024, 2, 15)
    assert mapper.extract_date_from_name("Clip_230704") == datetime(2023, 7, 4)
    assert mapper.extract_date_from_name("Short_96_03_04") == datetime(2017, 5, 25)
    assert mapper.extract_date_from_name("not-a-date") is None
    assert mapper.extract_date_from_name("2023-13-45") is None
    assert mapper.extract_date_from_name("") is None


def test_mapper_tree_dates_sizes_and_ascii_tree(tmp_path):
    root = tmp_path / "MapRoot"
    root.mkdir()
    write_file(root, "Project_1402_02_15/edit.prproj", b"project-file" * 50, datetime(2024, 6, 1, 12, 0, 0))
    write_file(root, "Project_1402_02_15/clip.mp4", b"media" * 100, datetime(2020, 1, 1, 12, 0, 0))
    write_file(root, "Project_1402_02_15/Sub/deep.wav", b"audio" * 60, datetime(2021, 3, 3, 12, 0, 0))
    write_file(root, "Extra/Child/note.bin", b"zzz", datetime(2022, 1, 1, 12, 0, 0))

    result = mapper.scan_tree(str(root), collect_files=True)
    assert not result.cancelled
    assert result.root is not None
    assert len(result.files) == 4
    assert all("/" in f.rel_path or "\\" not in f.rel_path for f in result.files)

    project = _find_node(result.root, "Project_1402_02_15")
    assert project is not None
    expected_size = (
        len(b"project-file" * 50) + len(b"media" * 100) + len(b"audio" * 60)
    )
    assert project.size == expected_size
    assert project.edit_date == datetime(2024, 6, 1, 12, 0, 0)
    assert project.media_date == datetime(2020, 1, 1, 12, 0, 0)
    assert project.name_date == datetime(2023, 5, 5)
    assert result.root.size == expected_size + 3
    assert result.file_count == 4

    greg = mapper.render_tree(result.root, calendar="gregorian")
    shamsi = mapper.render_tree(result.root, calendar="shamsi")
    for conn in ("├──", "└──", "│   "):
        assert conn in greg
    assert "Project_1402_02_15" in greg
    assert "[2024/06/01 Edit | Media: 2020/01/01]" in greg
    assert f"({mapper.format_size(expected_size)})" in greg
    assert "1403/03/12" in shamsi
    assert "2024/06/01" not in shamsi

    # Depth / line limits keep AI tree snippets compact.
    shallow = mapper.render_tree(result.root, calendar="gregorian", max_depth=1)
    assert "Project_1402_02_15" in shallow
    assert "Sub" not in shallow
    limited = mapper.render_tree(result.root, calendar="gregorian", max_lines=2)
    assert "(truncated)" in limited


def test_cache_folding_and_ignored_directories(tmp_path):
    root = tmp_path / "CacheRoot"
    root.mkdir()
    write_file(root, "Premiere/Adobe Premiere Pro Audio Previews/Sub/cache.wav", b"cachebytes" * 10)
    write_file(root, "Premiere/cacheclip/deep/peaks.pk", b"p" * 30)
    write_file(root, "Premiere/real.mp4", b"realvideo" * 20)
    write_file(root, "$RECYCLE.BIN/secret.mp4", b"recycled")
    write_file(root, "System Volume Information/tracking.log", b"sys")
    write_file(root, "_DRIVERADAR_QUARANTINE_20240101_000000/Old/dup.mp4", b"quarantine")

    result = mapper.scan_tree(str(root), collect_files=True)
    root_names = {c.name for c in result.root.children}
    assert root_names == {"Premiere"}

    premiere = _find_node(result.root, "Premiere")
    cache = _find_node(result.root, "Adobe Premiere Pro Audio Previews")
    cacheclip = _find_node(result.root, "cacheclip")
    assert cache is not None and cache.folded is True and cache.children == []
    assert cache.size == len(b"cachebytes" * 10)
    assert cache.file_count == 1
    assert cacheclip is not None and cacheclip.folded is True and cacheclip.children == []
    assert premiere.size == len(b"cachebytes" * 10) + len(b"p" * 30) + len(b"realvideo" * 20)
    # Folded children are still included in the parent size.
    rendered = mapper.render_tree(result.root, calendar="gregorian")
    assert "cache.wav" not in rendered
    assert "Adobe Premiere Pro Audio Previews" in rendered


def test_loop_protection_skips_reparse_points_and_visited_paths(tmp_path, monkeypatch):
    root = tmp_path / "LoopRoot"
    root.mkdir()
    folder = root / "FolderA"
    folder.mkdir()
    write_file(folder, "file.bin", b"payload-123")
    link = folder / "LoopBack"

    created = False
    try:
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(root), str(link))
            created = True
        else:
            os.symlink(str(root), str(link), target_is_directory=True)
            created = True
    except Exception:
        created = False

    if not created:
        # Fallback: emulate a junction with a real directory and reparse detection.
        (link).mkdir()
        write_file(link, "again.bin", b"again")
        real_entry_reparse = mapper._entry_is_reparse
        monkeypatch.setattr(
            mapper,
            "_entry_is_reparse",
            lambda entry: entry.name == "LoopBack" or real_entry_reparse(entry),
        )
    else:
        assert mapper._is_reparse_point(str(link)) is True

    result = mapper.scan_tree(str(root), collect_files=True)
    assert not result.cancelled
    assert result.file_count == 1
    assert result.root.size == len(b"payload-123")
    folder_node = _find_node(result.root, "FolderA")
    assert folder_node is not None
    assert folder_node.children == []

    if created:
        # Even if reparse detection is disabled, the normalized visited set must stop the loop.
        monkeypatch.setattr(mapper, "_entry_is_reparse", lambda entry: False)
        result2 = mapper.scan_tree(str(root), collect_files=True)
        assert not result2.cancelled
        assert result2.file_count == 1
        assert result2.root.size == len(b"payload-123")


def test_date_fallback_and_media_name_date(tmp_path):
    root = tmp_path / "DatedRoot"
    root.mkdir()
    write_file(root, "1399_12_29_clip/clip.mp4", b"x" * 10, datetime(2019, 5, 5, 10, 0, 0))
    empty = root / "Empty_1401_05_10"
    empty.mkdir()
    result = mapper.scan_tree(str(root), collect_files=True)
    empty_node = _find_node(result.root, "Empty_1401_05_10")
    assert empty_node is not None
    assert empty_node.size == 0
    assert empty_node.name_date == datetime(2022, 8, 1)
    clip_folder = _find_node(result.root, "1399_12_29_clip")
    assert clip_folder.name_date == datetime(2021, 3, 19)
    rendered = mapper.render_tree(result.root, calendar="gregorian")
    assert "Name]" in rendered
    assert "(0 B) Empty_1401_05_10" in rendered
