# Changelog

All notable changes to DriveRadar are documented in this file.
The project follows [Semantic Versioning](https://semver.org/).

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
