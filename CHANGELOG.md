# Changelog

All notable changes to DriveRadar are documented in this file.
The project follows [Semantic Versioning](https://semver.org/).

## [3.7.0] - 2026-12-27

### Fixed
- **SHA-256 Pause/Resume Restarting From 0%:** Fixed all three root causes so full SHA-256 verification resumes exactly where it stopped without re-walking folders or re-hashing verified files:
  - **Shard-Safe `full_sha256` Persistence:** `CatalogDB.update_full_sha256(volume_serial, file_id, full_sha256, rel_path)` now always targets the exact per-drive shard selected by `volume_serial` (never guessing by `file_id` alone, since row ids restart at `1` in every `Catalog_*.db` shard) and falls back to `rel_path` when the row id drifted. Verified hashes are flushed every 25 files and immediately on pause/cancel/timeout/completion.
  - **Exact `paused_job` Stage & Target Serials:** Pausing during Step 2 (`Verifying full SHA-256`) from `start_verify_sha()`, `start_analyze()`, or the post-scan analysis stage of `start_scan()` now always persists `job_type` as `verify_sha` (targeted) or `analyze` (fleet-wide) — never `scan` — together with `target_serials`, `ignore_skip_flag`, `percent`, `verified_candidates`, `total_candidates`, and `paused_at`. `POST /api/resume` resumes directly into targeted verification or fleet analysis without re-running `index_drive()`.
  - **Pre-Counted Resume Progress:** `analyze_fleet()` splits all in-scope candidate files into `already_verified` and `pending_verify`, initializes `done`/`hashed_bytes` from persisted hashes, and emits the initial `Verifying full SHA-256` progress event at the previous percentage (e.g. `64.2%`) with a `Resuming…` detail instead of resetting to `0%`.

### Added
- **Per-Drive Multi-File AI Report Bundles with Summary vs. Detailed Modes:**
  - **Summary Mode (`خلاصه — مناسب هوش مصنوعی آنلاین`, default):** Compact LLM-friendly bundle containing `00_Fleet_Summary_AI_Brief.txt` (capacity table, folder-level duplicate rollup matrix, top 200 high-impact clusters `>= 100 MB`, single-copy risks, protected Collect summary, top 30 trim/camera collisions, strict JSON system prompt, and per-drive file index) plus one `Drive_<SafeLabel>_<SerialShort>_Summary.txt` per scanned drive with a complete depth-3 breadth-first project tree (all top-level and second-level folders included, zero mid-drive truncation, 0-byte empty folders skipped, noisy tool/camera leaf folders collapsed into one count line) and drive-specific duplicate/unique/risk summaries.
  - **Detailed Mode (`مفصل — آرشیو کامل بدون حذفیات`):** Zero-silent-truncation archive split into `00_Fleet_Overview_and_Prompt.txt`, `01_Duplicates_Major_100MB_Plus.txt`, `02_Duplicates_Under_100MB.txt`, `03_Trim_Collisions_Full.txt`, and `Drives/Drive_<SafeLabel>_<SerialShort>_Full_Tree.txt` with the 100% untruncated ASCII tree map for every drive (no 400-line cap).
  - **Backend Endpoints:** `POST /api/ai/export-brief` now accepts `{"mode": "summary"|"detailed", "choose_folder": bool, "output_dir": str|None}` and can open a native Windows folder picker (`tkinter.filedialog.askdirectory`); returns `output_dir`, `main_file`, per-file `name`/`path`/`size_bytes`/`size_fmt`/`drive_label`, totals, and a preview capped at 120 KB. Added `GET /api/ai/brief-preview?mode=summary` (compact `00_Fleet_Summary_AI_Brief.txt` for instant Copy Brief) and `POST /api/ai/reveal-brief`.
- **AI Brain Bridge UI Upgrades:** Added a segmented Summary/Detailed report mode selector with helper hint, four action buttons with unified outline SVG icons (`Export Report Bundle`, `Choose Folder & Export…`, `Reveal Report in Folder`, `Copy Summary Brief`), and a compact generated-file list with size badges under the buttons.

### Changed
- Version bumped to `v3.7.0`.

## [3.6.0] - 2026-12-22

### Added
- **3-Tier Duplicate Verification Strategy (`smart_hybrid`, `quick_hash`, `strict_sha256`):**
  - `smart_hybrid` (default): files strictly smaller than `smart_sha_max_bytes` (default `500 MB`) undergo full `SHA-256` verification (`verification_method="full_sha256"`), while large files `>= smart_sha_max_bytes` are verified via exact byte size + 3-point 192KB quick hash (`verification_method="quick_hash_large"`) with zero full-file disk reads.
  - `quick_hash`: promotes all matching exact byte size + 3-point quick-hash candidate groups directly to verified `DuplicateCluster` entries (`verification_method="quick_hash"`).
  - `strict_sha256`: requires full `SHA-256` for every candidate file regardless of size (`verification_method="full_sha256"`).
  - Explicit per-drive **Verify SHA-256 Only** (`ignore_skip_flag=True`) continues to compute full `SHA-256` for that drive's candidates.
- **Adaptive Timeout Scoping:** Updated `compute_adaptive_timeouts()` so `sha_stage_max_sec` only accounts for candidate groups that actually require full `SHA-256` under the active mode and threshold.
- **Safe Quarantine for Quick-Hash Verified Clusters:** Updated `ai_bridge.import_ai_plan()` and `Orchestrator._execute_quarantine_row()` so `QUARANTINE_DUPLICATES` works safely for `quick_hash_large` and `quick_hash` clusters. Before moving duplicates to `_DRIVERADAR_QUARANTINE_<timestamp>`, the orchestrator verifies that both the source duplicate and master file still exist on disk, match exact byte size, and match the recorded 3-point quick hash, then records the JSON undo manifest. Full `SHA-256` verification remains strictly mandatory for cross-drive `MOVE_PROJECT` transfers.
- **Settings Persistence & Bilingual UI Controls:** Persisted `verification_mode` and `smart_sha_max_mb` in `driveradar_fleet.db` and `/api/settings`; added the **Duplicate Verification Level / سطح تایید فایل‌های تکراری** segmented selector, conditional **Full SHA-256 Size Threshold (MB)** input, bilingual hints, and distinct verification badges on cluster cards (`تاییدشده با SHA-256` vs `بایت دقیق + هش ۳ نقطه‌ای`).
- **Tests:** Added `tests/test_verification_modes.py` covering all three modes, `compute_adaptive_timeouts()`, settings persistence/validation, and end-to-end `QUARANTINE_DUPLICATES` + 1-click Undo for `quick_hash_large` clusters.

### Changed
- Version bumped to `v3.6.0`.

## [3.5.0] - 2026-12-22

### Added
- **Per-Drive Sharded SQLite Catalog Architecture:** Split the monolithic `driveradar_catalog.db` into a tiny central fleet/settings database (`driveradar_fleet.db` storing `settings`, `fleet_drives`, `scan_history`, `batches`, `operations`, and `operation_files`) plus one standalone shard file per scanned drive inside `<app_dir>/catalogs/Catalog_<SafeLabel>_<SerialShort>.db` (storing `drives`, `files`, and `folders`).
- **WAL Mode & Catalog Size Optimization:** Enabled `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;` with automatic connection closing across fleet and shard databases so large journal files do not linger and reads never block writes. Dropped the redundant multi-megabyte `tree_json` blob from `drives` while preserving Shamsi/Gregorian calendar re-rendering via `mapper.tree_from_folder_records()`.
- **Seamless Auto-Migration on Startup:** Existing `driveradar_catalog.db` databases auto-migrate into `driveradar_fleet.db` and per-drive `catalogs/Catalog_*.db` shards (preserving settings, fleet registry, scan history, execution batches, files, folders, and tree maps while dropping `tree_json`), then safely rename the legacy file to `driveradar_catalog.db.migrated.bak`.
- **Per-Drive Shard Rename & Deletion Safety:** Renaming a drive safely renames its `Catalog_*.db` file (and locates shards by `*_SerialShort.db` suffix so renaming never orphans data). Added `CatalogDB.get_drive_db_info()`, `CatalogDB.delete_drive_catalog()`, `CatalogDB.vacuum_all()`, and `CatalogDB.get_db_stats()`.
- **New Backend API Endpoints:** Added `POST /api/drives/delete-catalog`, `POST /api/db/vacuum`, and `GET /api/db/stats`; exposed `db_path`, `db_filename`, `db_size_bytes`, and `db_size_fmt` on every drive card payload and `catalogs_dir` in `/api/settings`.
- **UI Catalog Size Visibility & Storage Manager:** Displayed each scanned drive's catalog `.db` size inside its metadata grid; added `Reveal Catalog File` and danger-tinted `Delete Drive Catalog` (with confirmation) to the card `⋮` menu; added a **Catalog Storage / مدیریت فضای دیتابیس و کاتالوگ‌ها** section inside Settings showing total catalog size, `catalogs/` folder path, per-drive shard list with quick reveal/delete buttons, **Open Catalogs Folder**, and **Compact Databases**.
- **Tests:** Added `tests/test_sharded_catalog.py` covering multi-drive sharding, cross-drive duplicate detection across shards, `POST /api/drives/delete-catalog` and `POST /api/db/vacuum`, shard rename safety, and legacy `driveradar_catalog.db` auto-migration. Stabilized background worker teardown in `tests/test_pause_resume.py`.

### Changed
- Version bumped to `v3.5.0`.

## [3.4.2] - 2026-12-22

### Fixed
- **Automatic Tree Map `.txt` Persistence & SQLite Variable Limit (>32,766 Files):** Replaced the `DELETE ... WHERE rel_path NOT IN (?, ...)` cleanup query in `radar_core/radar_engine.py` with a set-diff `executemany` delete so large drives (>32,766 files) finish cleanly instead of aborting before writing `maps/Map_*.txt`. `index_drive()` now writes the `utf-8-sig` tree map file atomically right after folder discovery (before file hashing starts) and again on completion; `AppController` also syncs missing map files on startup, when opening the Tree Maps folder, when switching calendar (`shamsi`/`gregorian`), and when renaming a drive (removing the old serial duplicate).
- **Stale `in_progress` Recovery & Per-Drive Resume:** Added `recover_stale_in_progress_drives()` on startup to promote 100%-indexed drives to `complete` and mark interrupted drives as `incomplete`. Fixed per-drive Resume from drive cards, kept explicit subfolder paths in `_resolve_drive()`, prevented Pause during `analyze`/`verify_sha` from prematurely draining the next queued item, and protected `current_job` when `start_analyze()` is rejected while busy.
- **SQLite Performance & Orchestrator Fixes:** Scoped `update_full_sha256()` counter updates to the single modified `volume_serial`, sped up `get_files()` using tuple fetches, and replaced the `IN (...)` query in `orchestrator._batch_result()` with a SQL `JOIN`. Fixed Windows Explorer `/select,` quoting for paths with spaces, guarded `print` under windowless `EXE`/`pythonw`, and avoided premature shutdown when Edge/Chrome hands off to an existing process.
- **UI, RTL & Large-Catalog Responsiveness:** Added `incomplete` and `queued` card states with `Restart from Scratch` menu action, 100-item pagination across all Findings tabs, 3,000-line instant preview for huge tree maps (with `Show Full Map` button and full-map Copy/Save), live SHA-256 progress updates, Explorer reveal buttons on Single-Copy Risk and Unverified tabs, non-scan job titles/elapsed timers in the Activity popover, dynamic Rename modal title, `Enter` submit shortcuts, localized reasons/errors, Persian copy fixes (`پوسته`, `سرعت‌ها`, etc.), light-mode tab counter contrast, RTL `align-self: flex-start` alignment for `.summary-metric-val`/`.shade-metric-val`, `.path-row` vertical centering, and `.ai-grid` `minmax(0, ...)` / `.code-box` `max-width: 100%` fix so opening the AI Brief preview never pushes the Plan JSON panel off-screen.
- **Localized Real README Screenshots:** Replaced the outdated `v3.3.0` placeholder SVGs (whose `rx="9999"` progress bars rendered as stretched ellipses in SVG viewers) with real high-DPI screenshots of the live `v3.4.2` UI — Persian RTL (`Vazirmatn`) screenshots in `README.md` (`docs/screenshots/fa/*.png`) and English LTR screenshots in `README.en.md` (`docs/screenshots/en/*.png`).
- **Tests:** Added `tests/test_tree_map_and_audit_fixes.py` covering immediate tree map writes, >32,766-file pruning, stale `in_progress` recovery, calendar re-rendering, subfolder preservation, and busy-job isolation; stabilized queue race tests in `tests/test_scan_queue_eta.py`.

### Changed
- Version bumped to `v3.4.2`.

## [3.4.1] - 2026-12-22

### Fixed
- **Startup Freeze With Large Existing Catalogs:** Added `verify_sha: bool = True` to `RadarEngine.analyze_fleet()` in `radar_core/radar_engine.py`. When `verify_sha=False`, Step 2 disk reads and full SHA-256 hashing (plus `os.path.exists` probes and live drive enumeration) are skipped completely, restoring cached `full_sha256` duplicate clusters, unverified quick-hash candidates, collect-folder unique assets, suspected trim/camera collisions, and single-copy folders directly from SQLite in milliseconds.
- **Non-Blocking `AppController.__init__()`:** Updated `AppController.__init__()` and `_analyze_now()` in `DriveRadar.py` to call `analyze_fleet(..., verify_sha=False)` on startup so the local HTTP server and desktop window open immediately even with huge indexed drives (~980,000+ files). Full SHA-256 disk hashing runs only in background worker threads (`start_analyze()`, `start_verify_sha()`, or post-scan background job).
- **Tests:** Added `tests/test_startup_no_sha.py` verifying `AppController.__init__()` restores cached findings quickly with zero SHA-256 disk reads while default `analyze_fleet(verify_sha=True)` continues to verify candidates.

### Changed
- Version bumped to `v3.4.1`.

## [3.4.0] - 2026-12-21

### Added
- **WinkAPI-Inspired Sidebar Dashboard Redesign:** Replaced the double sticky topbar + horizontal tab stack with a clean `.app-shell` layout: fixed inline-start sidebar (`236px` wide; right in RTL Persian, left in LTR English) that collapses into a smooth slide-over drawer below `960px`, grouped navigation (`Main` / `Tools`), quick language/calendar toggles in the sidebar footer, and a single sticky minimal topbar (`56px`) with section title, circular progress queue button, refresh, theme toggle, and quick tools dropdown.
- **Hero Gradient Overview Row:** Replaced the old `.fleet-progress-panel` with a 2-card overview row featuring an indigo-violet gradient hero card (fleet progress + white/glass CTA buttons) and a calm storage/radar summary card.
- **Configurable Font Size Setting:** Converted CSS typography to `rem` driven by `--base-font-size`, added a 4-preset segmented control in Settings (`Small` 13px, `Medium` 14px, `Large` 15.5px, `XL` 17px) with instant live preview, pre-paint `localStorage` caching, and SQLite persistence via `/api/settings` (`font_size_px`, validated `12`–`18`).
- **Unified Outline SVG Icons:** Replaced all raw emojis and inconsistent unicode glyphs across `ui/index.html` and `ui/app.js` with crisp 16–18px monochrome outline SVGs (`ICONS` helper).
- **Persian Toast Error Localization:** Added `localizeError()` in `ui/app.js` to translate common backend English errors into natural Persian.
- **Scan History Modal Wiring:** Wired the sidebar Scan History shortcut directly to `/api/scan-history`.

### Fixed
- **Resume Banner Overlap:** Moved `#resumeBanner` into normal document flow inside `#fleetSection` with explicit spacing (`margin: 0 0 18px 0;`) and a start accent bar so it never collides with the topbar or drive cards.
- **Pause/Resume Percentage Sync:** Unified `radar_core/radar_engine.py` live progress and checkpoint calculations on `done / total_files * 100`, and synchronized `paused_job.percent` from `checkpoint_json.percent` in `DriveRadar.py` so the resume banner, topbar ring, queue popover, and drive card badge always agree.
- **Typography Consistency:** Added `.num-ltr` so numbers, capacities, and percentages render in `Vazirmatn` with `tabular-nums` instead of switching to monospace inside Persian cards (reserving monospace strictly for serials, paths, hashes, and tree maps).
- **Unified Paused Drive Button Styling:** Replaced the solid green resume button with the unified primary violet button (`btn accent`).
- **Tests:** Added `tests/test_v340_settings_and_percent.py` covering `font_size_px` persistence/validation and `paused_job.percent` checkpoint synchronization.

### Changed
- Version bumped to `v3.4.0`.

## [3.3.2] - 2026-12-21

### Fixed
- **Compact Header Activity Icon & Solid-Glass Popover:** Removed the wide `#busyChip` bar from `.topbar` and replaced it with a compact `#queueBellBtn` (`36px × 36px`, `border-radius: 10px`) featuring an SVG circular progress ring (filling smoothly with `status.percent` and pulsing gently while active) and a `#queueCountBadge` corner counter pill (showing active + queued count, or `⏸` when a paused job exists). Redesigned `#scanQueueShade` as a solid, bleed-free popover (`background: var(--panel-solid); opacity: 1;`, `z-index: 95`) anchored beneath `#queueBellBtn` via `getBoundingClientRect()` with viewport edge clamping.
- **Popover Structure & Metrics:** Clean 3-section layout (header with total ETA badge and close button, active/paused task card with decimal progress, translated stage, single-line truncated filename, elapsed/remaining metrics, safety scan ceiling, and balanced side-by-side pause/cancel or resume/discard buttons, queued drives list with reorder/remove controls, and footer bar with Queue All Drives and Clear Queue).
- **Complete `active_scan` Status Payload:** Fixed `AppController.get_status()`, `start_scan()`, `_scan_job()`, `start_verify_sha()`, and `_process_scan_queue()` so `active_scan.display_name`, `active_scan.letter`, `active_scan.volume_serial`, `active_remaining_sec`, and `adaptive_max_sec` are always populated during active scans instead of showing `—`.
- **Responsive Layout & Crush-Proof Card Headers:** Updated `.cards` grid to `minmax(330px, 1fr)` (desktop), `minmax(290px, 1fr)` (`<=1100px`), and `1fr` (`<=680px`); converted `.drive-card-head` into a 2-row header with truncated drive name + monospace `.drive-letter-pill.ltr` + `⋮` button in row 1 and serial + status badges in row 2; added sticky `.main-tabs-bar` (`top: 56px`), single-row responsive topbar down to small screens, `minmax(175px, 1fr)` KPI grid, and `<=920px` AI grid stacking.
- **HTML Escaping & Persian Translation Fixes:** Fixed double-escaped `ltr(...)` inside `esc(t("badgePaused", ...))` and `esc(t("btnResumeScan", ...))` plus raw HTML strings written into `.textContent` in `renderResumeBanner()`. Added Persian stage translation for `"Indexing files (3-point quick hash)"` and related stage names; updated `"سقف تایم‌وت استراتژی"` to `"حداکثر زمان ایمنی اسکن"`, and ensured the connected-but-unscanned fleet banner shows whenever `connected_serials.length > 0` and `mapped === 0`.

### Changed
- Version bumped to `v3.3.2`.

## [3.3.1] - 2026-12-21

### Fixed
- **Persistent floating card `⋮` menu:** Replaced per-card nested dropdown menus inside `#driveCards` with one shared floating `#cardContextMenu` popover inside `<body>`, positioned via `getBoundingClientRect()` with RTL/LTR edge clamping. Background 2-second `poll()` refreshes no longer close open menus; menus close cleanly on outside click, `Escape`, scroll/resize, or item selection.
- **No card header overlap:** Removed `position: absolute` from `.card-menu-btn` and moved it inline inside `.drive-head-actions` alongside the status badge with theme-aware styling. Aligned icons and consistent hover color across all menu items (`Verify SHA-256 Only`, `Disable/Enable Auto SHA-256`, `Rename Drive`, `View Tree Map`).
- **Windows-style drive card titles:** Stopped using raw hex volume serials as card primary titles when a volume has no label. Titles now show `<BaseName> (<Letter>)` (or `Local Disk` / `درایو محلی` fallback), wrapped in `.ltr` for clean RTL rendering; hardware serial (`SN: XXXX-XXXX`) stays neatly in the subtitle row.
- **Light Mode & focus-ring polish:** Added `--topbar-bg` for `.topbar` in Dark and Light modes, improved Light Mode contrast for `.brand-name`, `.btn.ghost`, `.top-actions`, hover items, and progress tracks; switched `.seg button.active` text to `#FFFFFF` on `var(--accent-gradient)`; replaced harsh black click outlines on tabs/buttons with soft `:focus-visible` violet rings.
- **Top menu icon & RTL polish:** Replaced the `🗺` map icon on the Tree Maps Folder menu item with `📂` and aligned all menu icons evenly; set `dir="auto"` and RTL placeholder styling on `#planText` so Persian placeholders read right-to-left while pasted JSON switches to monospace LTR.
- **Persian copy polish:** Updated `ایندکس‌شده` → `بررسی‌شده`, `فایل‌های ایندکس‌شده` → `فایل‌های بررسی‌شده`, updated queue empty description to reference the AI Assistant tab, added a connected-but-unscanned fleet banner (`تعداد {n} هارد متصل است — برای شروع، روی «اسکن هارد» بزنید.`), and removed redundant `(Eject)` from Persian guides.
- **Render optimization:** `renderFleet()` now skips rewriting `#driveCards.innerHTML` when the serialized card signature has not changed.

### Changed
- Version bumped to `v3.3.1`.

## [3.3.0] - 2026-12-21

### Added
- Nocturnal Amethyst & Glass Studio visual identity: `#0B0A12` canvas, ambient violet/cyan radial halos, translucent `backdrop-filter: blur(14px)` glass panels, `14px` card radii, `9px` control radii, `9999px` pill badges, luminous `#A855F7` primary buttons with outer glow, and smooth `180ms` hover elevation/border-glow transitions.
- Light theme: crisp lavender-white `html[data-theme="light"]` variables, persisted in `localStorage` under `driveradar_theme` (default `"dark"`), with `#themeToggleBtn` in the topbar and a matching theme segment in the Settings modal.
- Luminous violet squircle brand badge (`.brand-dot`, `28px × 28px`, `border-radius: 8px`, gradient fill).
- Dark terminal surface (`#090811`, violet border) for `#mapModalBody` and `#briefPreview`.

### Changed
- Replaced the flat yellow/teal brutalist palette in `ui/style.css` with nocturnal amethyst-violet accents; all four `docs/screenshots/*.svg` previews re-rendered to match.
- Version bumped to `v3.3.0`.

## [3.2.1] - 2026-12-21

### Added
- Per-drive SHA-256 opt-out: `drives` gains `skip_auto_sha INTEGER DEFAULT 0` (safe `ALTER TABLE` migration) plus `CatalogDB.set_drive_skip_auto_sha(volume_serial, skip)`.
- Scoped & respectful `analyze_fleet(target_serials, ignore_skip_flag)`: target-scoped verification only touches candidate groups containing files from `target_serials`; drives with `skip_auto_sha=1` are left in unverified clusters (never quarantined) while keeping their tree maps intact for the AI Brief.
- Live item progress in SHA-256 stage: `progress_cb("Verifying full SHA-256", pct, "{done:,} / {total_candidates:,} · {name}")`.
- Auto-mark cancelled SHA-256 drives: cancelling verification calls `set_drive_skip_auto_sha(serial, True)` for the affected drives so future scans do not restart SHA-256 on them.
- `AppController.start_verify_sha(volume_serial)` clears `skip_auto_sha` and runs targeted SHA-256 verification without re-walking; enqueues a `verify_sha` queue task when busy.
- New endpoints: `POST /api/verify-sha/start` and `POST /api/drives/toggle-auto-sha`; `skip_auto_sha` exposed in `/api/poll` drive cards.

### Changed
- Drive cards: removed footer Rename button; added compact corner `⋮` menu (Verify SHA-256 Only, Toggle Auto SHA-256, Rename Drive, View Tree Map) and a subtle `Auto SHA off` badge when `skip_auto_sha` is set.
- Live decimal progress: `#busyPct` and `#scanQueueShade` show one-decimal percent plus `status.detail` (e.g. `2,193 / 18,420 · filename.mp4`) updated every 2 seconds.
- Version bumped to `v3.2.1`.

## [3.2.0] - 2026-12-21

### Added
- Checkpointed Pause & Cross-Reboot Resume: `index_drive()` now checkpoints every 250 files (or every 10 seconds) into SQLite (`ON CONFLICT(volume_serial, rel_path) DO UPDATE`), so interrupting a multi-terabyte scan loses no progress.
- `CatalogDB.upsert_files_checkpoint()` atomically upserts file batches and refreshes drive counters (`file_count`, `total_indexed_bytes`, `quick_hashed_count`, `full_sha_count`, `scan_state`, `checkpoint_json`) without deleting earlier chunks.
- `drives` gains `scan_state` (`in_progress | paused | complete`) and `checkpoint_json` via safe `ALTER TABLE` migration.
- `index_drive(resume=True)` reuses already-checkpointed files (matching size + mtime + quick hash) without re-reading from disk; `pause_event` flushes + persists `scan_state='paused'` with `{"done", "total", "percent", "paused_at"}` and returns a partial result; clean finish prunes deleted files and marks `scan_state='complete'`.
- `analyze_fleet(pause_event)` stops full SHA-256 verification on pause, returns partial `RadarFindings` (`is_paused`, `verified_candidates`, `total_candidates`) from verified hashes so far, and resumes on restart by skipping already-verified files.
- `AppController.pause_event` + persistent `paused_job` in SQLite `settings`; `POST /api/pause` saves progress and keeps `scan_queue` intact; `POST /api/resume` resumes the exact interrupted job then drains the queue; `POST /api/pause/discard` clears the paused state.
- Graceful shutdown hooks (`SIGTERM`, `SIGINT`, `/api/shutdown`, `atexit`) trigger `pause_event` and flush `paused_job` + `scan_queue` to SQLite before exit.
- `get_status()`/`/api/poll` expose `paused_job` and `has_resumable_work`.
- UI: separate `⏸️ Pause` and `✕ Cancel` buttons while busy, high-visibility resume banner (Drives tab + topbar shade) that survives reboots, paused drive-card badge (`متوقف‌شده ({pct}٪)`) and resume button (`ادامه اسکن`), natural Persian strings with `.ltr` for percents/serials/paths.

### Changed
- Version bumped to `v3.2.0`.

## [3.1.0] - 2026-12-21

### Added
- Adaptive scan timeouts: `compute_adaptive_timeouts()` scales scan/stall timeouts by drive type and used bytes, with a stall watchdog that cancels hung scans via `CancelSynchronousIo` (`FileStallTimeoutError`).
- Scan queue & ETA system: when a scan is already running, `start_scan()` auto-enqueues the request (deduped by volume serial) and `_process_scan_queue()` starts the next online drive when the current one finishes. Unplugged queued drives are skipped cleanly.
- Three-tier self-learning scan-duration estimator (`estimate_scan_duration`): drive history (high), fleet/drive-type history (medium), hardware baseline (low). ETA shown for active scan and every queued item in `/api/status`.
- Scan history modal: `record_scan_history()` / `get_scan_history()` persist up to 200 scan runs; exposed via `GET /api/scan-history`. `append_scan_error()` trims per-drive warnings to 50.
- Persian (fa) localization for queue/history UI, plus scan-shade overlay, busy queue chip, and history modal table styles.
- Scan-queue management endpoints: `POST /api/scan-queue/reorder`, `/api/scan-queue/remove`, `/api/scan-queue/clear`.

### Changed
- Removed redundant **Register & Scan** button; drives auto-register on scan (already in 3.0.3, retained).
- Version bumped to `v3.1.0`.

## [3.0.3] - 2026-12-21

### Added
- Persistent data directory: the SQLite catalog (`driveradar_catalog.db`), undo manifests and tree maps now live in `%LOCALAPPDATA%\DriveRadar` on Windows (`~/.driveradar` on Linux/macOS) instead of next to the executable, with a `DRIVERADAR_DATA_DIR` override for tests/portable mode and automatic one-time migration of an existing catalog. The Settings modal shows the active data folder with an **Open Data Folder** button.
- Automatic `.txt` tree map export on every drive scan and `/api/drive-map` request, saved as UTF-8 with BOM (`utf-8-sig`) to `<app_dir>/maps/Map_<Label>_<Serial>.txt` for Windows Notepad and browser uploads.
- Drive Map modal now shows the saved file path and adds **Reveal in Folder** (opens Explorer with the map file selected), **Copy Map**, and **Save As...** actions. The main menu gains a **Tree Maps Folder** shortcut.
- Findings are restored automatically from the existing catalog on startup, so reopening the app immediately shows previous analysis results.

### Changed
- Drives are auto-registered on scan: the redundant **Register & Scan** button was removed from drive cards, leaving one primary **Scan Drive / Rescan** button plus a subtle **Rename** action for custom nicknames. The toolbar **Register Drive Name** button remains for pre-registering offline drives.

### Fixed
- Opening a folder via `/api/open-explorer` now opens that folder itself in Explorer instead of selecting it inside its parent directory.

## [3.0.2] - 2026-12-21

### Fixed
- Windows multi-drive enumeration: `GetLogicalDriveStringsW` now re-allocates when the buffer is too small and slices the raw NUL-separated buffer instead of `buf.value`, so all logical drives are detected instead of only the first (`C:\`).
- Backend watchdog premature shutdown: every HTTP request (`/api/poll`, `/api/status`, `/api/drives`, `/api/analyze/start`, ...) now refreshes `ctrl.last_ping` at the start of `do_GET`/`do_POST`, and the idle watchdog timeout is raised from 40s to 90s so the local server stays alive while the UI polls.
- UI: a single localized disconnect notice instead of repeated `Failed to fetch` toasts while the server is unreachable, plus `navigator.sendBeacon("/api/shutdown")` on `beforeunload` for a clean shutdown.

## [3.0.1] - 2026-12-20

### Added
- Google Fonts `Vazirmatn` (300–800) stylesheet fallback in `ui/index.html`, while keeping the local `@font-face` (`local("Vazirmatn")` + `/fonts/Vazirmatn.woff2`) for offline use.
- Strict Vazirmatn inheritance for `html[lang="fa"]`, `body`, `button`, `input` and `textarea`.
- `.ltr` bidi-isolation utility and `.ltr` wrappers around all technical/Latin values (file and capacity sizes, volume serial numbers, drive letters, file paths and SHA-256 hashes).
- Four-tab top navigation (`Drives`, `Radar Findings`, `AI Assistant`, `Execution Queue`) with live online, duplicate and pending-batch count badges; only the active section is shown.

### Changed
- Natural Persian terminology across the `fa` dictionary (drive fleet, AI assistant, action plan, execution queue phases, safety guardrails) with zero machine-translated or Pinglish phrasing.
- Cleaned up the Persian plan textarea placeholder so JSON examples no longer scramble RTL text.
- Version bumped to `v3.0.1`.

### Fixed
- RTL/Bidi glitches for sizes (`0 B`, `188.53 GB`, `6.78 GB`), serials (`6812-E1F9`), drive headers (`C:\ · SN: 6812-E1F9`), paths and hashes.
- Truncated `Collect/Clea…` stat subtitle now wraps cleanly instead of clipping.
- Untranslated English `drives` in Persian mode (`0 B · 0 درایو`).

## [3.0.0] - 2026-12-20

### Added
- **Auto-Radar engine** (`radar_core/radar_engine.py`) with single-pass drive indexing: one traversal builds the ASCII tree map and stores file metadata (size + 3-point quick hash) in SQLite (`driveradar_catalog.db`) keyed by hardware volume serial.
- **Automatic duplicate detection** across intra-drive and cross-drive scopes with strict `Size -> 3-point Quick Hash -> full SHA-256` verification and smart Master vs Cleanup ranking (Rush/Master/Final vs Copied_/Collect/Old/Backup/Temp, depth, mtime).
- **Protected unique Collect assets**: assets found only inside Collect/Cleanup folders are explicitly surfaced and protected from quarantine.
- **Read-only trim & collision radar**: suspected Premiere trimmed clips and camera filename collisions (for example `C0001.MP4`, `ZOOM0001.WAV`) with larger/longer master highlighting and optional `ffprobe.exe` duration extraction.
- **Single-copy high-risk folders**: configurable threshold (default 50 GB) for large folders with zero backup on any other drive in the fleet.
- **Hardware drive identity** (`radar_core/drive_identity.py`) via Windows `GetVolumeInformationW` Volume Serial Number + label + capacity, with live USB plug/unplug detection and drive-letter-independent resolution.
- **Pure-Python mapper** (`radar_core/mapper.py`) ported from the legacy mapping logic: iterative loop-protected traversal, reparse-point/junction skipping, ignored OS folders, folded media cache children, Edit/Media/Name/Fallback date resolution, and pure-Python Gregorian <-> Persian Shamsi conversion.
- **AI Brain Bridge** (`radar_core/ai_bridge.py`): token-efficient `DriveRadar_AI_Brief.txt` export and `DriveRadar Plan JSON` (`schema_version: "1.0"`) import with non-negotiable hard safety guardrails and explicit rejection reasons.
- **Drive-Swap Traffic Controller** (`radar_core/orchestrator.py`): SQLite-persisted fleet discovery (mapped/total progress) and a resumable execution queue that batches single-drive operations first (Batch A), then two-drive operations (Batch B), with per-file resumability after power loss or USB disconnect.
- **Atomic same-drive quarantine** into `_DRIVERADAR_QUARANTINE_<timestamp>` with incremental JSON undo manifests and 1-click Undo.
- **Verified copy/backup and MOVE_PROJECT**: streaming copy with full SHA-256 verification of the destination; MOVE_PROJECT quarantines source files only after each destination file passes full SHA-256 verification. Nothing is ever hard-deleted.
- **New bilingual brutalist dark UI** in `ui/` (Persian RTL Vazirmatn / English LTR Inter) with Drive Fleet cards, Radar Findings tabs, AI Brain Bridge, and Drive-Swap Execution Queue; secondary tools live in the `☰ Menu`.
- **Test suite** in `tests/` covering mapper, Auto-Radar, AI Bridge guardrails and orchestrator batching/resumability/quarantine/undo.
- **Documentation and release automation**: MIT `LICENSE`, bilingual `README.md` / `README.fa.md`, `CHANGELOG.md`, `Run_DriveRadar.bat`, `Build_EXE.bat`, and `.github/workflows/release.yml` (pytest + PyInstaller build + GitHub Release on tag push).

### Changed
- Entry point `DriveRadar.py` now serves the local HTTP API and `ui/` assets, opens an Edge/Chrome `--app=` desktop window, and dispatches native Windows Tk dialogs.
- Replaced the previous `vault_engine.py` / `ui_template.py` implementation with the `radar_core/` package and `ui/` front-end.
- Settings (language, calendar, large-folder threshold) are persisted in SQLite and exposed through the top menu.

### Security & Safety
- Hard guardrails reject hard deletes, permanent delete flags, SHA-256 verification bypass flags, quarantining masters or unique Collect assets, and overwriting larger/longer masters with smaller trimmed clips.
- Mandatory full SHA-256 verification for duplicate quarantine and MOVE_PROJECT source quarantine; failed verification fails closed.
- Zero external runtime dependencies (Python 3.10+ standard library only); `pytest` and `pyinstaller` are dev/build-only tools.

## [2.0.0] - 2026-12-20

### Added
- Native RTL Vazirmatn desktop web-app UI, local gadget-free window, and offline catalog keyed by drive label.
- Settings, offline catalog, undo history, CSV export and FFprobe tools moved into the top menu.

### Changed
- Redesigned UI with full RTL layout, row actions, and single-path / dual-path modes.

## [1.0.0] - 2026-12-20

### Added
- Initial Windows desktop prototype (Tkinter) with 3-stage SHA-256 verification (size -> 3-point quick hash -> full SHA-256), quarantine-by-move safety model, JSON undo manifests, and Persian quick-start guide.
