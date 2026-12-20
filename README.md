# DriveRadar v3.0.0

**Public open-source Windows archival radar, AI-assisted organizer, and multi-drive orchestrator for video/media archives.**

[English](README.md) | [فارسی](README.fa.md)

MIT License · Windows 10/11 · Python 3.10+ · **zero external pip dependencies at runtime** (`pytest` and `pyinstaller` are dev/build-only).

DriveRadar scans drives by hardware volume serial, builds compact ASCII tree maps, finds duplicates and archive risks automatically — **no manual Master/Cleanup split** — talks to any online LLM through a copy/paste or file-upload AI Brain Bridge with hard safety guardrails, and executes approved work through a resumable drive-swap queue that never hard-deletes anything.

---

## Screenshots (placeholders)

> Replace these SVG placeholders in `docs/screenshots/` with real captures after your first review run.

| Drive Fleet | Radar Findings |
|---|---|
| ![Drive Fleet placeholder](docs/screenshots/fleet.svg) | ![Radar Findings placeholder](docs/screenshots/findings.svg) |

| AI Brain Bridge | Drive-Swap Execution Queue |
|---|---|
| ![AI Brain Bridge placeholder](docs/screenshots/ai-bridge.svg) | ![Execution Queue placeholder](docs/screenshots/queue.svg) |

---

## Architecture

```mermaid
flowchart TD
    UI["ui/ — Desktop Web UI<br/>Persian RTL Vazirmatn · English LTR Inter<br/>Drive Fleet · Findings · AI Bridge · Queue"]
    ENTRY["DriveRadar.py<br/>Local HTTP server · Edge/Chrome --app= · Tk dialogs"]

    ID["radar_core/drive_identity.py<br/>Volume Serial Number (GetVolumeInformationW)<br/>label · capacity · live USB plug/unplug"]
    MAP["radar_core/mapper.py<br/>Loop-protected iterative traversal<br/>cache folding · dates · ASCII tree maps"]
    ENG["radar_core/radar_engine.py<br/>Single-pass indexing + Auto-Radar"]
    AI["radar_core/ai_bridge.py<br/>AI Brief export · Plan JSON import<br/>Hard safety guardrails"]
    ORCH["radar_core/orchestrator.py<br/>Fleet discovery + Drive-Swap queue<br/>SQLite state machine · resumable"]

    DB[("driveradar_catalog.db<br/>SQLite keyed by volume_serial")]
    QUAR["_DRIVERADAR_QUARANTINE_&lt;ts&gt;<br/>same-drive atomic moves<br/>+ undo_manifest JSON"]
    LLM["Any online LLM<br/>ChatGPT · Gemini · Claude · DeepSeek<br/>(no API key required)"]
    COPY["Two-drive verified copies<br/>streaming SHA-256"]

    UI <-->|"HTTP 127.0.0.1"| ENTRY
    ENTRY --> ID
    ENTRY --> MAP
    ENTRY --> ENG
    ENTRY --> AI
    ENTRY --> ORCH

    MAP -->|"single pass: tree + file metadata"| ENG
    ENG --> DB
    ID --> ORCH
    ORCH --> DB
    AI <-->|"DriveRadar_AI_Brief.txt / DriveRadar Plan JSON"| LLM
    ORCH --> QUAR
    ORCH --> COPY
```

### Module layout

| Path | Responsibility |
|---|---|
| `DriveRadar.py` | Entry point: local HTTP server, Edge/Chrome `--app=` desktop window, native Windows Tk dialogs. |
| `radar_core/drive_identity.py` | Hardware drive identity via Windows `GetVolumeInformationW` Volume Serial Number + Volume Label + total/free capacity; live USB plug/unplug polling. Drive letters are never used as identity. |
| `radar_core/mapper.py` | Pure-Python port of the smart mapper: loop-protected iterative traversal (skips reparse points/junctions + normalized visited set), ignored OS/junk folders, folded media cache children, Edit/Media/Name/Fallback date resolution, Gregorian + Shamsi formatting, compact ASCII trees (`├`, `└`, `│`). |
| `radar_core/radar_engine.py` | Single-pass indexing (tree map + SQLite metadata with 3-point quick hash) and Auto-Radar: exact duplicate clusters, protected unique Collect assets, read-only trim/camera collision warnings, single-copy high-risk folders. |
| `radar_core/ai_bridge.py` | Export `DriveRadar_AI_Brief.txt`; import `DriveRadar Plan JSON` (`schema_version: "1.0"`); validate every action against non-negotiable hard guardrails. |
| `radar_core/orchestrator.py` | SQLite-persisted Drive-Swap Traffic Controller: Phase 1 fleet discovery progress, Phase 2 minimized-swap batches (Batch A single-drive first, then Batch B two-drive), per-file resumability, 1-click undo manifests. |
| `ui/` | Vanilla HTML/CSS/JS desktop web UI (bilingual, no framework, no CDN). |
| `tests/` | Comprehensive `pytest` suite. |

---

## What Auto-Radar finds

1. **Exact duplicate clusters** — verified strictly through `Size -> 3-point Quick Hash (head/mid/tail 64KB) -> Full SHA-256`. Works inside one drive and across the entire fleet. Master vs Cleanup copy is ranked automatically using archive heuristics (`Rush`/`Master`/`Final` vs `Copied_`/`Collect`/`Old`/`Backup`/`Temp`, path depth, mtime).
2. **Unique assets inside Collect/Cleanup folders** — for example music or SFX that exists only inside a Premiere `Collect` folder. Explicitly surfaced and **protected from quarantine**.
3. **Suspected trimmed clips & camera filename collisions** — same filename such as `C0001.MP4` or `ZOOM0001.WAV` with different size/hash. **Read-only warning list**, always highlighting the larger/longer file as Master; optional `ffprobe.exe` duration extraction.
4. **Single-copy high-risk folders** — large folders (configurable threshold, default 50 GB) that exist on only one drive in the fleet with **zero backup** elsewhere.

Indexing is **single-pass**: one traversal of a drive simultaneously produces its ASCII tree map and stores file metadata (size + 3-point quick hash) in `driveradar_catalog.db`, keyed by `volume_serial`.

---

## AI Brain Bridge (no API key)

1. **Export Brief** — writes a compact, token-efficient `DriveRadar_AI_Brief.txt` containing:
   - fleet capacity table,
   - ASCII tree maps of all scanned drives,
   - detected duplicate clusters summary,
   - protected unique Collect assets,
   - suspected trim/collision warnings,
   - single-copy risk folders,
   - a strict system prompt asking any online LLM to return human advice **and** a structured `DriveRadar Plan JSON` block (`schema_version: "1.0"`).
2. Paste the brief into ChatGPT / Gemini / Claude / DeepSeek and copy the response (or upload the response file) into **Import AI Plan JSON**.
3. **Validate Plan** parses the plan and runs it through hard guardrails; unsafe instructions are visibly listed with the rejected rule and reason.

### Non-negotiable guardrails

- ❌ The AI **cannot** hard-delete files or source folders (`DELETE_FILES`, `HARD_DELETE`, `delete_source`, wipe/erase, etc. are rejected).
- ❌ The AI **cannot** bypass full SHA-256 verification for duplicates or MOVE_PROJECT (`skip_verification`, `bypass_sha256`, unverified clusters are rejected).
- ❌ The AI **cannot** quarantine a master copy or a unique file inside a Collect/Cleanup folder.
- ❌ The AI **cannot** overwrite a larger/longer master or camera-collision media file with a smaller trimmed clip.
- ❌ The AI **cannot** delete or quarantine a source folder before the destination copy passes full SHA-256 verification. `MOVE_PROJECT` copies first, verifies every file, and only then moves source files to `_DRIVERADAR_QUARANTINE_<timestamp>` — never deletes.

Allowed actions: `QUARANTINE_DUPLICATES`, `COPY_BACKUP`, `MOVE_PROJECT`, `RESCUE_UNIQUE`.

---

## Execution Queue — Drive-Swap Wizard

- **Phase 1 (Fleet Discovery):** register drive names or plug drives in one by one. The UI shows fleet progress (for example `3/14 drives mapped`) and guides: *plug in next drive → scan → done! safely eject and plug in the next drive.*
- **Phase 2 (Minimized-Swap Execution Queue):** approved safe actions are automatically batched to minimize plugging/unplugging power-brick HDDs:
  - **Batch A — single-drive first:** atomic same-drive moves into `_DRIVERADAR_QUARANTINE_<timestamp>` with a JSON undo manifest.
  - **Batch B — two-drive:** streaming copy + full SHA-256 verification. For `MOVE_PROJECT`, copy and SHA-256 verify first, then quarantine source files — never hard-delete.
- **Full resumability:** every completed file unit is persisted in SQLite. If power drops or a USB drive disconnects mid-job, the batch pauses safely and resumes from the **exact next file** once the required `volume_serial` drive(s) are reconnected.
- The UI polls connected drives every **2 seconds** and automatically lights up **Start This Batch** when all required volume serials are online.
- **1-click Undo:** every quarantine move writes a JSON manifest; Undo History restores files to their exact original paths.

---

## Quickstart (Windows)

### Requirements

- Windows 10/11
- Python 3.10+ (for running from source; the built EXE is standalone)
- Microsoft Edge or Google Chrome (for the `--app=` desktop window; falls back to the default browser)

No `pip install` is needed for the core runtime.

### Run from source

```bat
Run_DriveRadar.bat
```

or:

```bat
python DriveRadar.py
```

The app opens at a local `http://127.0.0.1:<port>` address in a clean desktop window. Data stays local in `driveradar_catalog.db` and `manifests/` beside the app.

### Typical workflow

1. **Drive Fleet** → plug in a drive → **Scan Drive**. One pass builds the tree map, computes 3-point quick hashes, indexes files in SQLite, and auto-analyzes the fleet.
2. Review **Radar Findings**: duplicate clusters, protected unique Collect assets, read-only trim/camera collisions, single-copy risk folders.
3. **AI Brain Bridge** → **Export Brief** → paste into any online LLM → import the response → **Validate Plan**.
4. Send safe actions to the **Execution Queue**, plug in the required drive(s), and press **Start This Batch** when it lights up.
5. Secondary tools (Settings, Undo History, CSV Export, FFprobe durations, language/calendar switch) live in the top **☰ Menu**.

### Build standalone EXE

```bat
Build_EXE.bat
```

Equivalent manual command:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name "DriveRadar" --add-data "ui;ui" DriveRadar.py
```

Output: `dist\DriveRadar.exe`.

### Run tests

```powershell
python -m pip install pytest
pytest -v
```

`pytest.ini` sets a workspace-local base temp directory (`.pytest_cache/pytest-tmp`) so tests run reliably even when the system temp profile is restricted.

---

## Settings

Available from **☰ Menu → Settings**:

- **Language:** فارسی (RTL, Vazirmatn) / English (LTR, Inter/Segoe UI)
- **Calendar:** Shamsi (Persian) / Gregorian for tree maps and AI briefs
- **Single-copy high-risk folder threshold (GB):** default 50 GB

Settings are persisted in SQLite. After changing the threshold, press **Analyze Fleet** again.

---

## Safety model summary

- **Zero hard deletes** — duplicates move to `_DRIVERADAR_QUARANTINE_<timestamp>` on the same drive (instant NTFS rename, no physical copy) with a JSON undo manifest.
- **3-stage verification** — exact size → 3-point quick hash (head/mid/tail 64 KB) → full SHA-256.
- **Fail closed** — changed hashes, missing drives, unverified offline candidates, unsafe overwrite attempts or verification errors stop the file/operation safely.
- **Drive-letter independence** — identity is the hardware Volume Serial Number, so swapping USB drives or shifting letters never confuses the catalog or resume logic.

---

## Repository layout

```text
DriveRadar/
├── DriveRadar.py
├── radar_core/
│   ├── __init__.py
│   ├── drive_identity.py
│   ├── mapper.py
│   ├── radar_engine.py
│   ├── ai_bridge.py
│   └── orchestrator.py
├── ui/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── tests/
│   ├── conftest.py
│   ├── test_mapper.py
│   ├── test_radar_engine.py
│   ├── test_ai_bridge.py
│   └── test_orchestrator.py
├── docs/screenshots/
├── .github/workflows/release.yml
├── LICENSE
├── README.md
├── README.fa.md
├── CHANGELOG.md
├── pytest.ini
├── Run_DriveRadar.bat
└── Build_EXE.bat
```

Runtime files created beside the app / executable: `driveradar_catalog.db`, `manifests/`, `DriveRadar_AI_Brief.txt` (ignored by git).

---

## GitHub Release automation

`.github/workflows/release.yml` triggers on tag pushes (`v*`):

1. `pytest -v`
2. Build `DriveRadar.exe` with PyInstaller (including the `ui/` folder)
3. Upload the EXE artifact
4. Publish a GitHub Release with auto-generated notes and `DriveRadar.exe` attached

To release:

```powershell
git tag -a v3.0.0 -m "DriveRadar v3.0.0 - Public Archival Radar, AI Bridge & Drive-Swap Orchestrator"
git push origin main --tags
```

---

## License

[MIT](LICENSE) © 2026 DriveRadar Contributors
