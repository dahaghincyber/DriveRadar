# -*- coding: utf-8 -*-
"""DriveRadar v3.7.0 - Entry Point.

Starts a local HTTP server, opens a clean Edge/Chrome ``--app=`` desktop window
and exposes native Windows Tk dialogs on the main thread. All core logic lives
in ``radar_core/`` and the web UI in ``ui/``.

Zero external runtime dependencies (Python 3.10+ standard library only).
"""

from __future__ import annotations

import http.server
import json
import os
import queue
import shutil
import signal
import socketserver
import subprocess
import sys
import atexit
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

from radar_core import __version__ as CORE_VERSION
from radar_core import ai_bridge, drive_identity
from radar_core.ai_bridge import AIPlanError, PlanValidationResult
from radar_core.orchestrator import Orchestrator
from radar_core.radar_engine import (
    DEFAULT_LARGE_FOLDER_BYTES,
    DEFAULT_VERIFICATION_MODE,
    VALID_VERIFICATION_MODES,
    FileStallTimeoutError,
    RadarEngine,
    RadarFindings,
    compute_adaptive_timeouts,
    export_findings_csv,
    find_ffprobe,
    format_duration,
    format_size,
    win_long_path,
)

APP_VERSION = "3.7.0"


def _code_dir() -> str:
    """Directory holding DriveRadar.py / the frozen executable (legacy data location)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_app_dir() -> str:
    """Persistent application data directory.

    Honors ``DRIVERADAR_DATA_DIR`` for tests/portable mode, otherwise defaults to
    ``%LOCALAPPDATA%\\DriveRadar`` on Windows and ``~/.driveradar`` elsewhere.
    Automatically migrates an existing catalog next to the executable/script.
    """
    env_dir = os.environ.get("DRIVERADAR_DATA_DIR")
    if env_dir:
        data_dir = env_dir
    elif os.name == "nt":
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "DriveRadar")
    else:
        data_dir = os.path.join(os.path.expanduser("~"), ".driveradar")
    os.makedirs(data_dir, exist_ok=True)

    old_db = os.path.join(_code_dir(), "driveradar_catalog.db")
    new_db = os.path.join(data_dir, "driveradar_catalog.db")
    new_fleet_db = os.path.join(data_dir, "driveradar_fleet.db")
    migrated_bak = os.path.join(data_dir, "driveradar_catalog.db.migrated.bak")
    if (
        os.path.isfile(old_db)
        and not os.path.isfile(new_db)
        and not os.path.isfile(new_fleet_db)
        and not os.path.isfile(migrated_bak)
    ):
        try:
            shutil.copy2(old_db, new_db)
        except OSError:
            pass
    return data_dir


def get_bundle_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


class DialogDispatcher:
    """Runs native Windows Tk file dialogs safely on the main thread."""

    def __init__(self):
        self.req_q: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.shutdown_event = threading.Event()
        self.tk_root = None

    def request_dialog(self, kind: str, **kwargs) -> Optional[str]:
        ev = threading.Event()
        box = {"result": None}
        self.req_q.put({"kind": kind, "kwargs": kwargs, "event": ev, "box": box})
        ev.wait()
        return box["result"]

    def run_main_loop(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
        except Exception:
            return

        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass

        root = tk.Tk()
        root.withdraw()
        self.tk_root = root

        def poll():
            if self.shutdown_event.is_set():
                try:
                    root.destroy()
                except Exception:
                    pass
                return
            try:
                while True:
                    req = self.req_q.get_nowait()
                    kind = req["kind"]
                    kw = req["kwargs"]
                    res = None
                    try:
                        root.attributes("-topmost", True)
                        root.lift()
                        root.focus_force()
                        if kind == "folder":
                            res = filedialog.askdirectory(
                                parent=root, title=kw.get("title", "Select folder")
                            )
                        elif kind == "open_plan":
                            res = filedialog.askopenfilename(
                                parent=root,
                                title=kw.get("title", "Select AI Plan JSON"),
                                filetypes=[("Plan files", "*.json *.txt"), ("All files", "*.*")],
                            )
                        elif kind == "open_json":
                            res = filedialog.askopenfilename(
                                parent=root,
                                title=kw.get("title", "Select manifest"),
                                filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
                            )
                        elif kind == "save_csv":
                            res = filedialog.asksaveasfilename(
                                parent=root,
                                title=kw.get("title", "Save CSV report"),
                                defaultextension=".csv",
                                filetypes=[("CSV File", "*.csv")],
                                initialfile=kw.get("initialfile", "DriveRadar_Report.csv"),
                            )
                        elif kind == "save_brief":
                            res = filedialog.asksaveasfilename(
                                parent=root,
                                title=kw.get("title", "Save AI Brief"),
                                defaultextension=".txt",
                                filetypes=[("Text File", "*.txt")],
                                initialfile=kw.get("initialfile", "DriveRadar_AI_Brief.txt"),
                            )
                        root.attributes("-topmost", False)
                    except Exception:
                        res = None
                    req["box"]["result"] = os.path.abspath(res) if res else None
                    req["event"].set()
            except queue.Empty:
                pass
            root.after(40, poll)

        root.after(40, poll)
        root.mainloop()


class AppController:
    def __init__(self, app_dir: Optional[str] = None, dialog_dispatcher: Optional[DialogDispatcher] = None):
        self.app_dir = app_dir or get_app_dir()
        self.bundle_dir = get_bundle_dir()
        self.dialog_dispatcher = dialog_dispatcher
        self.engine = RadarEngine(self.app_dir)
        self.catalog = self.engine.catalog
        self.manifests_dir = os.path.join(self.app_dir, "manifests")
        self.maps_dir = os.path.join(self.app_dir, "maps")
        os.makedirs(self.maps_dir, exist_ok=True)
        self.orchestrator = Orchestrator(
            self.engine.db_path,
            app_dir=self.app_dir,
            manifests_dir=self.manifests_dir,
        )

        self.lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.busy = False
        self.stage = ""
        self.percent = 0.0
        self.detail = ""
        self.last_error = ""
        self.last_result: Any = None
        self.last_action = ""

        self.findings: Optional[RadarFindings] = None
        self.ai_validation: Optional[PlanValidationResult] = None
        self.last_brief_path: str = ""
        self.last_ping = time.time()
        self.shutdown_requested = threading.Event()
        self.scanning_serials: set = set()
        self.pause_event = threading.Event()
        self.current_job: Dict[str, Any] = {}
        self.job_started_at: Optional[float] = None
        self._pending_analyze_serials: set = set()
        # Active full SHA-256 verification intent (used to persist an exact,
        # resumable ``paused_job`` when Step 2 is interrupted).
        self._verify_targets: set = set()
        self._verify_ignore_skip: bool = False
        self._verify_active: bool = False
        self.last_brief_dir: str = ""
        self.last_brief_main_file: str = ""
        self.last_brief_files: List[Dict[str, Any]] = []

        # Sequential scan queue (persisted in SQLite settings under "scan_queue").
        self.scan_queue: List[Dict[str, Any]] = []
        self.active_scan: Optional[Dict[str, Any]] = None
        self._next_queue_id = 1

        self._load_settings()

        # Heal drives left in scan_state='in_progress' by an earlier crash/cancel,
        # and ensure every mapped drive in SQLite already has its .txt file in maps/.
        try:
            self.catalog.recover_stale_in_progress_drives()
        except Exception:
            pass
        try:
            self.sync_drive_map_files(force=False)
        except Exception:
            pass

        # Auto-restore radar findings from the existing catalog on startup using
        # cached SQLite data only (verify_sha=False) so reopening never blocks
        # on disk reads or full SHA-256 hashing.
        try:
            if self.catalog.list_drives():
                self._analyze_now(verify_sha=False)
        except Exception:
            self.findings = None

    # -- settings ---------------------------------------------------------
    def _load_settings(self) -> None:
        raw_vmode = (
            self.catalog.get_setting("verification_mode", DEFAULT_VERIFICATION_MODE)
            or DEFAULT_VERIFICATION_MODE
        ).strip()
        if raw_vmode not in VALID_VERIFICATION_MODES:
            raw_vmode = DEFAULT_VERIFICATION_MODE
        try:
            raw_max_mb = float(self.catalog.get_setting("smart_sha_max_mb", "500") or 500)
            if raw_max_mb < 1 or raw_max_mb > 100000:
                raw_max_mb = 500.0
        except (TypeError, ValueError):
            raw_max_mb = 500.0
        self.settings = {
            "language": self.catalog.get_setting("language", "fa") or "fa",
            "calendar": self.catalog.get_setting("calendar", "shamsi") or "shamsi",
            "large_folder_gb": float(
                self.catalog.get_setting("large_folder_gb", str(DEFAULT_LARGE_FOLDER_BYTES / (1024 ** 3)))
                or 50
            ),
            "include_hidden_scan": False,
            "stall_timeout_sec": float(self.catalog.get_setting("stall_timeout_sec", "45") or 45),
            "font_size_px": self._normalize_font_size(self.catalog.get_setting("font_size_px", "14")),
            "verification_mode": raw_vmode,
            "smart_sha_max_mb": raw_max_mb,
        }
        try:
            raw = self.catalog.get_setting("scan_queue", "[]") or "[]"
            self.scan_queue = json.loads(raw)
            if not isinstance(self.scan_queue, list):
                self.scan_queue = []
        except (json.JSONDecodeError, TypeError):
            self.scan_queue = []
        for item in self.scan_queue:
            try:
                qid = int(item.get("id", 0))
                if qid >= self._next_queue_id:
                    self._next_queue_id = qid + 1
            except (TypeError, ValueError):
                pass
        try:
            raw = self.catalog.get_setting("paused_job") or ""
            self._paused_job = json.loads(raw) if raw else None
            if not isinstance(self._paused_job, dict):
                self._paused_job = None
        except (json.JSONDecodeError, TypeError):
            self._paused_job = None

    def _persist_scan_queue(self) -> None:
        self.catalog.set_setting("scan_queue", json.dumps(self.scan_queue, ensure_ascii=False))

    def _persist_paused_job(self, job: Optional[Dict[str, Any]]) -> None:
        self._paused_job = job
        if job is None:
            self.catalog.set_setting("paused_job", "")
        else:
            self.catalog.set_setting(
                "paused_job", json.dumps(job, ensure_ascii=False)
            )

    @staticmethod
    def _normalize_font_size(raw: Any, default: float = 14.0) -> float:
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return default
        if val < 12.0 or val > 18.0:
            return default
        return val

    def _checkpoint_for_serial(self, serial: str) -> Optional[Dict[str, Any]]:
        serial = str(serial or "").strip().upper()
        if not serial:
            return None
        try:
            cat = self.catalog.get_drive(serial)
        except Exception:
            return None
        if not cat:
            return None
        try:
            cj = json.loads(cat.get("checkpoint_json") or "{}")
        except Exception:
            return None
        if not isinstance(cj, dict):
            return None
        try:
            pct = round(float(cj.get("percent", 0.0) or 0.0), 1)
        except (TypeError, ValueError):
            pct = 0.0
        done = cj.get("done")
        total = cj.get("total")
        return {
            "scan_state": str(cat.get("scan_state") or ""),
            "percent": pct,
            "completed_files": int(done) if done is not None else None,
            "total_files": int(total) if total is not None else None,
        }

    def _sync_paused_job_from_checkpoint(self, job: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not isinstance(job, dict):
            return job
        serial = str(job.get("volume_serial") or "").strip().upper()
        if not serial or str(job.get("job_type", "scan")) != "scan":
            return job
        cp = self._checkpoint_for_serial(serial)
        if not cp:
            return job
        if cp["scan_state"] in ("paused", "incomplete") or job.get("percent") is None:
            synced = dict(job)
            synced["percent"] = cp["percent"]
            if cp["completed_files"] is not None:
                synced["completed_files"] = cp["completed_files"]
            if cp["total_files"] is not None:
                synced["total_files"] = cp["total_files"]
            return synced
        return job

    def _capture_paused_job(self) -> Dict[str, Any]:
        """Build a persisted ``paused_job`` record from the active job + progress.

        A pause raised while Step 2 (full SHA-256 verification) of an analyze /
        verify_sha job is running must never degrade into ``job_type="scan"``:
        that would make Resume re-walk every already-indexed folder. The exact
        stage, target serials and skip-flag intent are preserved instead.
        """
        with self.lock:
            job = dict(self.current_job or {})
            pct = float(self.percent or 0.0)
            stage = str(self.stage or "")
            res = self.last_result
            verify_targets = set(self._verify_targets or [])
            verify_ignore_skip = bool(self._verify_ignore_skip)
            verify_active = bool(self._verify_active)
            scan_serials = set(self.scanning_serials or [])
        completed = total = None
        if isinstance(res, dict):
            completed = res.get("completed_files")
            total = res.get("total_files")
            if res.get("percent") is not None:
                try:
                    pct = float(res.get("percent"))  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    pass
        if not job.get("volume_serial") and isinstance(res, dict):
            job["volume_serial"] = res.get("volume_serial", "")
        job_type = str(job.get("job_type", "scan") or "scan")
        if job_type not in ("scan", "analyze", "verify_sha"):
            # Any other background action (batch/csv/ffprobe/aibrief) is not
            # resumable work; fall back to the drive scan intent.
            job_type = "scan"
        record = {
            "job_type": job_type,
            "volume_serial": str(job.get("volume_serial", "") or ""),
            "display_name": job.get("display_name", ""),
            "letter": job.get("letter", ""),
            "path": job.get("path", ""),
            "percent": round(pct, 1),
            "completed_files": int(completed) if completed is not None else None,
            "total_files": int(total) if total is not None else None,
            "paused_at": datetime.now().isoformat(),
        }

        if job_type in ("analyze", "verify_sha") or verify_active or self._is_sha_stage(stage):
            # Step 2 (full SHA-256) pause: always persist an analysis-flavoured
            # resume record so Resume never re-walks the already-indexed folders.
            targets = sorted({str(s).upper() for s in verify_targets if str(s).strip()})
            if not targets and job_type == "verify_sha":
                serial = str(job.get("volume_serial") or "").strip().upper()
                if serial:
                    targets = [serial]
            ignore_skip = verify_ignore_skip or job_type == "verify_sha"
            record["job_type"] = "verify_sha" if targets else "analyze"
            record["stage"] = stage or "Verifying full SHA-256"
            record["target_serials"] = targets
            record["ignore_skip_flag"] = bool(ignore_skip) if targets else False
            if not record["volume_serial"] and len(targets) == 1:
                record["volume_serial"] = targets[0]
            elif len(targets) > 1 and str(record["volume_serial"]).upper() not in targets:
                record["volume_serial"] = targets[0]
            if isinstance(res, dict):
                if res.get("verified_candidates") is not None:
                    record["verified_candidates"] = int(res["verified_candidates"])
                if res.get("total_candidates") is not None:
                    record["total_candidates"] = int(res["total_candidates"])
                elif record.get("total_files") is not None:
                    record["total_candidates"] = int(record["total_files"])
            if "verified_candidates" not in record:
                record["verified_candidates"] = int(completed) if completed is not None else None
            if "total_candidates" not in record:
                record["total_candidates"] = int(total) if total is not None else None
            return record

        return self._sync_paused_job_from_checkpoint(record) or record

    @staticmethod
    def _is_sha_stage(stage: str) -> bool:
        s = (stage or "").strip().lower()
        return "verifying full sha" in s or "verifying sha-256" in s

    def pause(self) -> Dict[str, Any]:
        """Gracefully pause the active scan/analyze job and persist resume state.

        Sets ``pause_event`` so the worker flushes its current checkpoint, saves
        ``paused_job`` to SQLite settings, and leaves ``scan_queue`` intact.
        """
        with self.lock:
            busy = self.busy
        if not busy:
            return {"ok": True, "paused": False, "reason": "idle"}
        self.pause_event.set()
        paused_job = self._capture_paused_job()
        self._persist_paused_job(paused_job)
        # scan_queue stays intact in SQLite (it is persisted on every mutation).
        return {"ok": True, "paused": True, "paused_job": paused_job}

    def resume(self, volume_serial: Optional[str] = None) -> Dict[str, Any]:
        """Clear ``paused_job`` and resume the interrupted job (or a specific drive)."""
        target_serial = (volume_serial or "").strip().upper()
        # If a pause was just requested and the worker is finishing its final
        # microsecond of teardown, wait briefly so an immediate Resume click succeeds.
        if self.busy and self.pause_event.is_set():
            deadline = time.time() + 2.0
            while self.busy and time.time() < deadline:
                time.sleep(0.01)
        with self.lock:
            busy = self.busy
            if busy:
                return {"ok": False, "error": "Another operation is already running.", "resumed": False}
            saved = dict(self._paused_job or {})
            if target_serial:
                saved_serial = str(saved.get("volume_serial") or "").strip().upper()
                if saved and saved_serial == target_serial:
                    job = saved
                    self._persist_paused_job(None)
                else:
                    cat = self.catalog.get_drive(target_serial)
                    if not cat:
                        return {"ok": True, "resumed": False}
                    job = {
                        "job_type": "scan",
                        "volume_serial": target_serial,
                        "display_name": self._resolve_display_name(target_serial),
                        "path": cat.get("root_path") or "",
                    }
            else:
                job = saved
                self._persist_paused_job(None)
        if not job:
            return {"ok": True, "resumed": False}
        job_type = str(job.get("job_type", "scan"))
        target_serials = [
            str(s).strip().upper()
            for s in (job.get("target_serials") or [])
            if str(s).strip()
        ]
        if not target_serials:
            legacy_serial = str(job.get("volume_serial") or "").strip().upper()
            if job_type in ("analyze", "verify_sha") and legacy_serial:
                target_serials = [legacy_serial]
        if job_type == "verify_sha":
            # Resume DIRECTLY into targeted SHA-256 verification: no index_drive()
            # re-walk, no reset to 0% — persisted hashes are pre-counted.
            self.start_verify_sha(
                target_serials[0] if target_serials else str(job.get("volume_serial") or ""),
                target_serials=target_serials or None,
                ignore_skip_flag=bool(job.get("ignore_skip_flag", True)),
            )
        elif job_type == "analyze":
            self.start_analyze(
                target_serials=target_serials or None,
                ignore_skip_flag=bool(job.get("ignore_skip_flag", False)),
            )
        else:
            self.start_scan(
                path=job.get("path") or None,
                volume_serial=job.get("volume_serial") or None,
                resume=True,
            )
        return {"ok": True, "resumed": True, "job": job}

    def discard_paused(self, clear_queue: bool = False) -> Dict[str, Any]:
        """Drop the saved ``paused_job`` (optionally also the scan queue)."""
        discarded_serial = ""
        with self.lock:
            had = self._paused_job is not None
            if isinstance(self._paused_job, dict):
                discarded_serial = str(self._paused_job.get("volume_serial") or "").strip().upper()
            self._persist_paused_job(None)
            if clear_queue:
                self.scan_queue.clear()
                self._persist_scan_queue()
        if discarded_serial:
            try:
                cat = self.catalog.get_drive(discarded_serial)
                if cat and cat.get("scan_state") == "paused":
                    self.catalog.set_drive_scan_state(discarded_serial, "incomplete")
            except Exception:
                pass
        return {"ok": True, "discarded": had, "clear_queue": bool(clear_queue)}

    def prepare_shutdown(self) -> None:
        """Trigger a pause of the active worker and flush resume state before exit."""
        self.shutdown_requested.set()
        if self.dialog_dispatcher:
            self.dialog_dispatcher.shutdown_event.set()
        if self.busy:
            self.pause()
            deadline = time.time() + 8.0
            while self.busy and time.time() < deadline:
                time.sleep(0.1)
        self._persist_scan_queue()


    def get_settings(self) -> Dict:
        return {
            "language": self.settings.get("language", "fa"),
            "calendar": self.settings.get("calendar", "shamsi"),
            "large_folder_gb": float(self.settings.get("large_folder_gb", 50.0)),
            "stall_timeout_sec": float(self.settings.get("stall_timeout_sec", 45.0)),
            "font_size_px": float(self.settings.get("font_size_px", 14.0)),
            "verification_mode": self.settings.get("verification_mode", DEFAULT_VERIFICATION_MODE),
            "smart_sha_max_mb": float(self.settings.get("smart_sha_max_mb", 500.0)),
            "version": APP_VERSION,
            "app_dir": self.app_dir,
            "maps_dir": self.maps_dir,
            "catalogs_dir": self.catalog.catalogs_dir,
        }

    def get_db_stats(self) -> Dict[str, Any]:
        stats = self.catalog.get_db_stats()
        fleet_names: Dict[str, str] = {}
        try:
            for fr in self.orchestrator.get_fleet():
                s = str(fr.get("volume_serial") or "").strip().upper()
                if s:
                    fleet_names[s] = str(fr.get("display_name") or fr.get("label") or "").strip()
        except Exception:
            pass
        for item in stats.get("drives", []):
            s = str(item.get("volume_serial") or "").strip().upper()
            item["display_name"] = fleet_names.get(s) or item.get("label") or s or item.get("db_filename", "")
        return stats

    def delete_drive_catalog(self, volume_serial: str) -> Dict[str, Any]:
        serial = (volume_serial or "").strip().upper()
        if not serial:
            raise ValueError("volume_serial required")
        with self.lock:
            if serial in self.scanning_serials:
                raise RuntimeError("Cannot delete catalog while this drive is being scanned.")
            # Drop queued tasks for the deleted serial.
            before_q = len(self.scan_queue)
            self.scan_queue = [
                q for q in self.scan_queue if str(q.get("volume_serial") or "").upper() != serial
            ]
            if len(self.scan_queue) != before_q:
                self._persist_scan_queue()
            if isinstance(self._paused_job, dict) and str(self._paused_job.get("volume_serial") or "").upper() == serial:
                self._persist_paused_job(None)

        deleted = self.catalog.delete_drive_catalog(serial)
        try:
            if self.catalog.list_drives():
                self._analyze_now(verify_sha=False)
            else:
                self.findings = None
        except Exception:
            self.findings = None
        return {"ok": True, "deleted": bool(deleted), "volume_serial": serial}

    def update_settings(self, data: Dict[str, Any]) -> Dict:
        calendar_changed = False
        if "language" in data and data["language"] in ("fa", "en"):
            self.settings["language"] = data["language"]
            self.catalog.set_setting("language", data["language"])
        if "calendar" in data and data["calendar"] in ("shamsi", "gregorian"):
            if self.settings.get("calendar") != data["calendar"]:
                calendar_changed = True
            self.settings["calendar"] = data["calendar"]
            self.catalog.set_setting("calendar", data["calendar"])
        if "large_folder_gb" in data:
            try:
                val = float(data["large_folder_gb"])
                if val <= 0:
                    raise ValueError
                self.settings["large_folder_gb"] = val
                self.catalog.set_setting("large_folder_gb", str(val))
            except (TypeError, ValueError) as exc:
                raise ValueError("large_folder_gb must be a positive number") from exc
        if "stall_timeout_sec" in data:
            try:
                val = float(data["stall_timeout_sec"])
                if val <= 0:
                    raise ValueError
                self.settings["stall_timeout_sec"] = val
                self.catalog.set_setting("stall_timeout_sec", str(val))
            except (TypeError, ValueError) as exc:
                raise ValueError("stall_timeout_sec must be a positive number") from exc
        if "font_size_px" in data:
            try:
                val = float(data["font_size_px"])
                if val < 12 or val > 18:
                    raise ValueError
                self.settings["font_size_px"] = val
                self.catalog.set_setting("font_size_px", str(val))
            except (TypeError, ValueError) as exc:
                raise ValueError("font_size_px must be a number between 12 and 18") from exc
        if "verification_mode" in data:
            vmode = str(data["verification_mode"] or "").strip()
            if vmode not in VALID_VERIFICATION_MODES:
                raise ValueError(
                    f"verification_mode must be one of: {', '.join(VALID_VERIFICATION_MODES)}"
                )
            self.settings["verification_mode"] = vmode
            self.catalog.set_setting("verification_mode", vmode)
        if "smart_sha_max_mb" in data:
            try:
                val = float(data["smart_sha_max_mb"])
                if val < 1 or val > 100000:
                    raise ValueError
                self.settings["smart_sha_max_mb"] = val
                self.catalog.set_setting("smart_sha_max_mb", str(val))
            except (TypeError, ValueError) as exc:
                raise ValueError("smart_sha_max_mb must be a number between 1 and 100000") from exc
        if calendar_changed:
            try:
                self.sync_drive_map_files(force=True)
            except Exception:
                pass
        return self.get_settings()

    # -- background job handling -----------------------------------------
    def set_progress(self, stage: str, percent: float, detail: str = ""):
        with self.lock:
            self.stage = stage
            self.percent = max(0.0, min(100.0, float(percent or 0.0)))
            self.detail = detail

    def get_status(self) -> Dict:
        with self.lock:
            paused_job = dict(self._paused_job) if isinstance(self._paused_job, dict) else None
            busy_now = self.busy
            base = {
                "busy": busy_now,
                "stage": self.stage,
                "percent": self.percent,
                "detail": self.detail,
                "last_error": self.last_error,
                "last_result": self.last_result,
                "last_action": self.last_action,
                "version": APP_VERSION,
                "scanning_serials": sorted(self.scanning_serials),
                "paused_job": paused_job,
                "has_resumable_work": bool(paused_job or len(self.scan_queue) > 0),
            }
        if paused_job is not None and not busy_now:
            base["paused_job"] = self._sync_paused_job_from_checkpoint(paused_job)

        now = time.time()
        with self.lock:
            cur_job = dict(self.current_job or {})
            j_started = self.job_started_at
        base["current_job"] = cur_job if busy_now else None
        base["job_elapsed_sec"] = (
            round(max(0.0, now - float(j_started)), 1) if (busy_now and j_started) else None
        )
        active_remaining_sec: Optional[float] = None
        active_scan: Optional[Dict[str, Any]] = None
        with self.lock:
            scan = dict(self.active_scan) if self.active_scan else None
            pct = self.percent
            started_at = scan.get("started_at") if scan else None
            initial_eta = scan.get("initial_eta_sec") if scan else None

        active_scan = scan
        adaptive_max_sec: Optional[float] = None
        if active_scan is not None:
            with self.lock:
                job = dict(self.current_job or {})
            if not active_scan.get("volume_serial") and job.get("volume_serial"):
                active_scan["volume_serial"] = str(job["volume_serial"]).upper()
            if not active_scan.get("display_name"):
                active_scan["display_name"] = (
                    str(job.get("display_name") or "").strip()
                    or str(active_scan.get("label") or "").strip()
                    or str(active_scan.get("volume_serial") or "").strip()
                )
            if not active_scan.get("letter") and job.get("letter"):
                active_scan["letter"] = str(job["letter"])
            elapsed_now = max(0.0, now - float(started_at or now))
            active_scan["elapsed_sec"] = round(elapsed_now, 1)
            raw_max = active_scan.get("adaptive_max_sec")
            if raw_max is not None:
                try:
                    adaptive_max_sec = float(raw_max)
                except (TypeError, ValueError):
                    adaptive_max_sec = None
            if adaptive_max_sec is None and initial_eta:
                try:
                    adaptive_max_sec = max(60.0, round(float(initial_eta) * 1.5, 1))
                    active_scan["adaptive_max_sec"] = adaptive_max_sec
                except (TypeError, ValueError):
                    adaptive_max_sec = None
        if scan and initial_eta:
            elapsed = now - float(started_at or now)
            observed: Optional[float] = None
            if pct > 3.0 and elapsed > 2.0 and pct > 0:
                pace = pct / elapsed  # percent per second
                if pace > 0:
                    observed = (100.0 - pct) / pace
            if observed is not None:
                active_remaining_sec = max(0.0, float(observed))
            else:
                active_remaining_sec = max(0.0, float(initial_eta) - elapsed)
        if active_scan is not None and active_remaining_sec is not None:
            active_scan["remaining_sec"] = round(active_remaining_sec, 1)

        # Fresh ETA for every queued item, leveraging newly completed scans in history.
        queue_out: List[Dict[str, Any]] = []
        queue_remaining_sec = 0.0
        with self.lock:
            queue_items = [dict(q) for q in self.scan_queue]
        for q in queue_items:
            est = self.catalog.estimate_scan_duration(
                str(q.get("volume_serial", "")),
                used_bytes=int(q.get("used_bytes", 0) or 0),
                drive_type=str(q.get("drive_type", "removable") or "removable"),
                cached_file_count=int(q.get("cached_file_count", 0) or 0),
            )
            q["estimated_sec"] = est["estimated_sec"]
            q["estimated_fmt"] = est["estimated_fmt"]
            q["eta_source"] = est["source"]
            queue_out.append(q)
            queue_remaining_sec += float(est["estimated_sec"])

        if active_remaining_sec is not None:
            queue_remaining_sec += active_remaining_sec

        base["active_scan"] = active_scan
        base["active_remaining_sec"] = round(active_remaining_sec, 1) if active_remaining_sec is not None else None
        base["adaptive_max_sec"] = round(adaptive_max_sec, 1) if adaptive_max_sec is not None else None
        base["scan_queue"] = queue_out
        base["scan_queue_length"] = len(queue_out)
        base["queue_total_remaining_sec"] = round(queue_remaining_sec, 1)
        return base

    def _run_bg(self, fn, action_name: str = "", current_job: Optional[Dict[str, Any]] = None):
        with self.lock:
            if self.busy:
                raise RuntimeError("Another operation is already running.")
            self.busy = True
            self.last_error = ""
            self.last_result = None
            self.last_action = action_name
            self.percent = 0.0
            self.stage = "Preparing..."
            self.detail = ""
            self.current_job = dict(current_job or {"job_type": action_name or "job"})
            self.job_started_at = time.time()
            self.cancel_event.clear()
            self.pause_event.clear()

        def wrapper():
            try:
                res = fn()
                with self.lock:
                    self.last_result = res
            except Exception as exc:
                with self.lock:
                    self.last_error = str(exc)
            finally:
                if self.pause_event.is_set():
                    with self.lock:
                        self.busy = False
                        self.current_job = {}
                        self.job_started_at = None
                else:
                    self._process_scan_queue(release_if_empty=True)

        threading.Thread(target=wrapper, daemon=True).start()

    # -- scan helpers -------------------------------------------------------
    def _resolve_display_name(
        self, serial: str, drive_info: Optional[drive_identity.DriveInfo] = None
    ) -> str:
        serial = (serial or "").strip().upper()
        try:
            for fr in self.orchestrator.get_fleet():
                if str(fr.get("volume_serial") or "").upper() == serial:
                    dn = str(fr.get("display_name") or "").strip()
                    if dn:
                        return dn
        except Exception:
            pass
        if drive_info and (drive_info.label or "").strip():
            return drive_info.label.strip()
        return serial or "Drive"

    def _resolve_drive(self, volume_serial: str, path: Optional[str] = None):
        serial = (volume_serial or "").strip().upper()
        drive_info = None
        scan_path = path
        try:
            live = drive_identity.list_drives()
        except Exception:
            live = []
        for d in live:
            if d.volume_serial.upper() == serial:
                drive_info = d
                if not scan_path:
                    scan_path = d.mount_point
                break
        if scan_path is None:
            cat = self.catalog.get_drive(serial)
            if cat and cat.get("root_path") and os.path.exists(win_long_path(cat["root_path"])):
                scan_path = cat["root_path"]
        if not scan_path:
            raise ValueError("A drive or folder path is required for scanning.")
        scan_path = os.path.abspath(scan_path)
        if not os.path.exists(win_long_path(scan_path)):
            raise FileNotFoundError(scan_path)
        if drive_info is None:
            drive_info = drive_identity.get_volume_info(scan_path)
        serial = drive_info.volume_serial.upper()
        return drive_info, scan_path, serial

    def _scan_job(
        self,
        serial: str,
        path: str,
        drive_info: drive_identity.DriveInfo,
        used_bytes: int,
        display_name: str,
        resume: bool = False,
    ) -> Dict:
        calendar = self.settings.get("calendar", "shamsi")
        stall_timeout = float(self.settings.get("stall_timeout_sec", 45.0))
        timeouts = compute_adaptive_timeouts(drive_info, used_bytes=used_bytes)
        with self.lock:
            self.scanning_serials.add(serial)
            if self.active_scan is not None:
                self.active_scan["volume_serial"] = serial
                self.active_scan["display_name"] = display_name or self.active_scan.get("display_name") or serial
                self.active_scan["letter"] = drive_info.letter or self.active_scan.get("letter") or ""
                self.active_scan["adaptive_max_sec"] = timeouts["scan_timeout_sec"]
        res = self.engine.index_drive(
            path,
            calendar=calendar,
            drive_info=drive_info,
            cancel_event=self.cancel_event,
            pause_event=self.pause_event,
            resume=resume,
            progress_cb=self.set_progress,
            scan_timeout_sec=timeouts["scan_timeout_sec"],
            stall_timeout_sec=stall_timeout,
        )
        if res.get("paused"):
            # Worker flushed its checkpoint and exited; keep scan_state='paused'
            # in the catalog, sync paused_job percent from the flushed checkpoint,
            # and do not record history or drain the queue yet.
            cp = self._checkpoint_for_serial(serial)
            synced_pct = round(float((cp or {}).get("percent", res.get("percent", 0.0)) or 0.0), 1)
            with self.lock:
                self.percent = synced_pct
                if isinstance(self._paused_job, dict) and str(self._paused_job.get("volume_serial") or "").upper() == serial:
                    updated = dict(self._paused_job)
                    updated["percent"] = synced_pct
                    if res.get("completed_files") is not None:
                        updated["completed_files"] = int(res["completed_files"])
                    if res.get("total_files") is not None:
                        updated["total_files"] = int(res["total_files"])
                    self._persist_paused_job(updated)
            return res
        timed_out = bool(res.get("timed_out") or res.get("timeout_reached"))
        if not res.get("cancelled"):
            self.orchestrator.record_scan(
                serial,
                display_name=drive_info.label or None,
                label=drive_info.label or "",
                total_bytes=int(drive_info.total_bytes),
                free_bytes=int(drive_info.free_bytes),
                file_count=int(res.get("file_count", 0)),
                total_indexed_bytes=int(res.get("total_bytes", 0)),
            )
            # Save the .txt tree map file immediately after indexing + fleet registration,
            # BEFORE SHA-256 verification (_analyze_now) runs!
            try:
                self.save_drive_map_file(serial, calendar=calendar)
            except Exception:
                pass
            duration = float(res.get("elapsed_sec", 0.0) or 0.0)
            fc = int(res.get("file_count", 0))
            tib = int(res.get("total_bytes", 0))
            self.catalog.record_scan_history(
                serial,
                display_name=drive_info.label or "",
                label=drive_info.label or "",
                drive_type=drive_info.drive_type or "",
                used_bytes=used_bytes,
                file_count=fc,
                folder_count=int(res.get("folder_count", 0)),
                duration_sec=duration,
                files_per_sec=(fc / duration) if duration > 0 else 0.0,
                mb_per_sec=((tib / 1e6) / duration) if duration > 0 else 0.0,
                timed_out=timed_out,
            )
            findings = None
            # Defer fleet analysis until the last queued drive finishes so the
            # final drive verifies exactly the scanned batch (target_serials).
            with self.lock:
                self._pending_analyze_serials.add(serial)
                queue_empty = not self.scan_queue
            if queue_empty:
                batch = set(self._pending_analyze_serials)
                self._pending_analyze_serials.clear()
                findings = self._analyze_now(target_serials=batch, progress_cb=self.set_progress)
            if findings is not None and getattr(findings, "_timed_out", False):
                timed_out = True
            try:
                self.save_drive_map_file(serial, calendar=calendar)
            except Exception:
                pass
            out = dict(res)
            if findings is not None:
                out["findings_stats"] = findings.to_dict()["stats"]
            out["timed_out"] = timed_out
            return out
        return res

    def _run_scan_wrapper(self, serial: str, fn) -> None:
        def wrapped():
            res = None
            try:
                res = fn()
                with self.lock:
                    self.last_result = res
            except Exception as exc:
                with self.lock:
                    self.last_error = str(exc)
            finally:
                was_paused = isinstance(res, dict) and res.get("paused")
                with self.lock:
                    self.scanning_serials.discard(serial)
                    if not was_paused:
                        self.active_scan = None
                    else:
                        self.active_scan = dict(self.active_scan or {})
                        self.active_scan["status"] = "paused"
                        self.busy = False
                if not was_paused:
                    self._process_scan_queue(release_if_empty=True)

        threading.Thread(target=wrapped, daemon=True).start()

    def _process_scan_queue(self, *, release_if_empty: bool = False) -> None:
        """Pop the next online queued drive and start scanning it.

        Called whenever a scan finishes (or gracefully times out). Unplugged
        queued drives are skipped cleanly without touching their data.
        When ``release_if_empty`` is True, the caller kept ``self.busy = True``
        to prevent any race window between finishing one job and popping the next.
        """
        with self.lock:
            if not release_if_empty and self.busy:
                return
                if not self.scan_queue:
                    if release_if_empty:
                        self.busy = False
                        self.current_job = {}
                        self.job_started_at = None
                    return
            # Hold busy=True across queue pop + persist so waiters never observe
            # busy=False with an empty queue before the next job starts.
            self.busy = True
            live_serials: Set[str] = set()
            try:
                live_serials = {d.volume_serial.upper() for d in drive_identity.list_drives()}
            except Exception:
                pass
            target: Optional[Dict[str, Any]] = None
            while self.scan_queue:
                item = self.scan_queue[0]
                if str(item.get("volume_serial", "")).upper() in live_serials:
                    target = item
                    break
                # Unplugged: skip cleanly, never quarantine anything.
                self.scan_queue.pop(0)
            if target is None:
                self._persist_scan_queue()
                self.busy = False
                self.current_job = {}
                self.job_started_at = None
                return
            self.scan_queue.pop(0)
            self._persist_scan_queue()
            if target.get("task_type") == "verify_sha":
                serial = str(target["volume_serial"]).upper()
                v_name = self._resolve_display_name(serial)
                self.busy = True
                self.last_error = ""
                self.last_result = None
                self.last_action = f"verify_sha:{serial}"
                self.percent = 0.0
                self.stage = "Verifying SHA-256..."
                self.detail = ""
                self.cancel_event.clear()
                self.pause_event.clear()
                now_started = time.time()
                self.job_started_at = now_started
                self.active_scan = {
                    "id": target.get("id"),
                    "volume_serial": serial,
                    "display_name": v_name,
                    "letter": target.get("letter", ""),
                    "path": target.get("path", ""),
                    "started_at": now_started,
                    "initial_eta_sec": 60.0,
                    "adaptive_max_sec": 3600.0,
                    "status": "scanning",
                    "task_type": "verify_sha",
                }
                self.current_job = {
                    "job_type": "verify_sha",
                    "volume_serial": serial,
                    "display_name": v_name,
                }

                def run_verify() -> None:
                    try:
                        self._analyze_now(
                            target_serials={serial}, ignore_skip_flag=True, progress_cb=self.set_progress
                        )
                    finally:
                        was_paused = self.pause_event.is_set()
                        with self.lock:
                            self.active_scan = None
                            self.current_job = {}
                            self.job_started_at = None
                            if was_paused:
                                self.busy = False
                        if not was_paused:
                            self._process_scan_queue(release_if_empty=True)

                threading.Thread(target=run_verify, daemon=True).start()
                return

            serial = str(target["volume_serial"]).upper()
            self.busy = True
            self.last_error = ""
            self.last_result = None
            self.last_action = f"scan:{serial}"
            self.percent = 0.0
            self.stage = "Preparing..."
            self.detail = ""
            self.cancel_event.clear()
            self.pause_event.clear()
            self.active_scan = dict(target)
            self.current_job = {
                "job_type": "scan",
                "volume_serial": serial,
                "display_name": target.get("display_name", ""),
                "letter": target.get("letter", ""),
                "path": target.get("path", ""),
                "id": target.get("id"),
            }
            now_started = time.time()
            self.job_started_at = now_started
            self.active_scan["status"] = "scanning"
            self.active_scan["started_at"] = now_started
            path = target.get("path") or ""

        try:
            drive_info, scan_path, serial = self._resolve_drive(serial, path)
        except Exception as exc:
            with self.lock:
                self.last_error = str(exc)
                self.active_scan = None
            self._process_scan_queue(release_if_empty=True)
            return
        used_bytes = int(drive_info.used_bytes)
        display_name = self._resolve_display_name(serial, drive_info)
        est = self.catalog.estimate_scan_duration(
            serial, used_bytes=used_bytes, drive_type=drive_info.drive_type or "removable"
        )
        timeouts = compute_adaptive_timeouts(drive_info, used_bytes=used_bytes)
        with self.lock:
            self.active_scan["volume_serial"] = serial
            self.active_scan["display_name"] = display_name
            self.active_scan["letter"] = drive_info.letter or ""
            self.active_scan["path"] = scan_path
            self.active_scan["initial_eta_sec"] = est["estimated_sec"]
            self.active_scan["estimated_fmt"] = est["estimated_fmt"]
            self.active_scan["eta_source"] = est["source"]
            self.active_scan["adaptive_max_sec"] = timeouts["scan_timeout_sec"]
            self.current_job = {
                "job_type": "scan",
                "volume_serial": serial,
                "display_name": display_name,
                "letter": drive_info.letter or "",
                "path": scan_path,
                "id": target.get("id"),
            }
        self._run_scan_wrapper(serial, lambda: self._scan_job(serial, scan_path, drive_info, used_bytes, display_name))

    # -- scanning & analysis ---------------------------------------------
    def _analyze_now(
        self,
        progress_cb=None,
        target_serials=None,
        ignore_skip_flag=False,
        verify_sha: bool = True,
    ) -> RadarFindings:
        threshold_gb = float(self.settings.get("large_folder_gb", 50.0))
        threshold_bytes = int(threshold_gb * (1024 ** 3))
        verification_mode = self.settings.get("verification_mode", DEFAULT_VERIFICATION_MODE)
        smart_sha_max_mb = float(self.settings.get("smart_sha_max_mb", 500.0))
        smart_sha_max_bytes = int(smart_sha_max_mb * 1024 * 1024)
        live = []
        if verify_sha:
            try:
                live = drive_identity.list_drives()
            except Exception:
                live = []
        with self.lock:
            self._verify_targets = {str(s).upper() for s in (target_serials or []) if str(s).strip()}
            self._verify_ignore_skip = bool(ignore_skip_flag)
            self._verify_active = bool(verify_sha)
        try:
            findings = self.engine.analyze_fleet(
                online_drives=live,
                large_folder_threshold=threshold_bytes,
                cancel_event=self.cancel_event,
                pause_event=self.pause_event,
                progress_cb=progress_cb,
                target_serials=target_serials,
                ignore_skip_flag=ignore_skip_flag,
                verify_sha=verify_sha,
                verification_mode=verification_mode,
                smart_sha_max_bytes=smart_sha_max_bytes,
            )
        finally:
            with self.lock:
                self._verify_targets = set()
                self._verify_ignore_skip = False
                self._verify_active = False
        if isinstance(getattr(findings, "verified_candidates", None), int):
            with self.lock:
                self.last_result = {
                    "verified_candidates": findings.verified_candidates,
                    "total_candidates": findings.total_candidates,
                    "paused": bool(findings.is_paused),
                }
        if findings.is_paused:
            self._sync_paused_job_after_sha_pause(findings)
        self.findings = findings
        return findings

    def _sync_paused_job_after_sha_pause(self, findings: RadarFindings) -> None:
        """Persist final verified/total counts and the real progress percentage
        into the saved ``paused_job`` once the SHA-256 worker has unwound."""
        with self.lock:
            job = self._paused_job
            if not isinstance(job, dict):
                return
            updated = dict(job)
            verified = int(getattr(findings, "verified_candidates", 0) or 0)
            total = int(getattr(findings, "total_candidates", 0) or 0)
            updated["verified_candidates"] = verified
            updated["total_candidates"] = total
            if self._is_sha_stage(self.stage):
                updated["percent"] = round(float(self.percent or 0.0), 1)
            elif total > 0:
                updated["percent"] = round(
                    min(80.0, 20.0 + 60.0 * (verified / max(1, total))), 1
                )
            updated["stage"] = self.stage or updated.get("stage") or "Verifying full SHA-256"
            updated["paused_at"] = datetime.now().isoformat()
            if updated.get("job_type") not in ("verify_sha", "analyze"):
                targets = [
                    str(s).strip().upper()
                    for s in (updated.get("target_serials") or [])
                    if str(s).strip()
                ]
                updated["job_type"] = "verify_sha" if targets else "analyze"
        self._persist_paused_job(updated)

    def start_scan(self, path: Optional[str] = None, volume_serial: Optional[str] = None, resume: bool = False):
        drive_info, scan_path, serial = self._resolve_drive(volume_serial or "", path)
        used_bytes = int(drive_info.used_bytes)
        drive_type = drive_info.drive_type or "removable"
        display_name = self._resolve_display_name(serial, drive_info)

        estimate = self.catalog.estimate_scan_duration(
            serial, used_bytes=used_bytes, drive_type=drive_type
        )
        timeouts = compute_adaptive_timeouts(drive_info, used_bytes=used_bytes)

        with self.lock:
            if self.busy:
                # Auto-enqueue instead of refusing: dedupe by volume serial.
                self.scan_queue = [q for q in self.scan_queue if q.get("volume_serial") != serial]
                item = {
                    "id": self._next_queue_id,
                    "volume_serial": serial,
                    "display_name": display_name,
                    "label": drive_info.label or "",
                    "letter": drive_info.letter,
                    "path": scan_path,
                    "used_bytes": used_bytes,
                    "drive_type": drive_type,
                    "total_bytes": int(drive_info.total_bytes),
                    "free_bytes": int(drive_info.free_bytes),
                    "estimated_sec": estimate["estimated_sec"],
                    "estimated_fmt": estimate["estimated_fmt"],
                    "eta_source": estimate["source"],
                    "status": "queued",
                    "queued_at": time.time(),
                }
                self._next_queue_id += 1
                self.scan_queue.append(item)
                self._persist_scan_queue()
                return {
                    "ok": True,
                    "queued": True,
                    "position": len(self.scan_queue),
                    "id": item["id"],
                    "volume_serial": serial,
                    "path": scan_path,
                    "estimated_sec": estimate["estimated_sec"],
                    "estimated_fmt": estimate["estimated_fmt"],
                    "eta_source": estimate["source"],
                }

            self.busy = True
            self.last_error = ""
            self.last_result = None
            self.last_action = f"scan:{serial}"
            self.percent = 0.0
            self.stage = "Preparing..."
            self.detail = ""
            self.cancel_event.clear()
            self.pause_event.clear()
            now_started = time.time()
            self.job_started_at = now_started
            if not resume and isinstance(self._paused_job, dict):
                if str(self._paused_job.get("volume_serial") or "").upper() == serial:
                    self._persist_paused_job(None)
            self.active_scan = {
                "id": self._next_queue_id,
                "volume_serial": serial,
                "display_name": display_name,
                "letter": drive_info.letter,
                "path": scan_path,
                "started_at": now_started,
                "initial_eta_sec": estimate["estimated_sec"],
                "estimated_fmt": estimate["estimated_fmt"],
                "eta_source": estimate["source"],
                "adaptive_max_sec": timeouts["scan_timeout_sec"],
                "status": "scanning",
                "resume": resume,
            }
            self.current_job = {
                "job_type": "scan",
                "volume_serial": serial,
                "display_name": display_name,
                "letter": drive_info.letter,
                "path": scan_path,
                "id": self._next_queue_id,
            }
            self._next_queue_id += 1

        self._run_scan_wrapper(serial, lambda: self._scan_job(serial, scan_path, drive_info, used_bytes, display_name, resume=resume))
        return {"ok": True, "volume_serial": serial, "path": scan_path, "queued": False}

    def start_analyze(self, target_serials=None, ignore_skip_flag: bool = False):
        def job():
            findings = self._analyze_now(
                progress_cb=self.set_progress,
                target_serials=target_serials,
                ignore_skip_flag=bool(ignore_skip_flag),
            )
            return {"stats": findings.to_dict()["stats"]}

        self._run_bg(
            job,
            action_name="analyze",
            current_job={"job_type": "analyze", "display_name": "Analyze Fleet"},
        )

    def start_verify_sha(
        self,
        volume_serial: str,
        target_serials: Optional[List[str]] = None,
        ignore_skip_flag: bool = True,
    ) -> Dict[str, Any]:
        """Verify full SHA-256 only for ``volume_serial`` without re-walking folders.

        Clears ``skip_auto_sha`` for the drive, then runs targeted analysis
        (``ignore_skip_flag=True``). If another operation is busy, enqueues a
        ``verify_sha`` task into ``scan_queue`` to run in turn.
        """
        serial = (volume_serial or "").strip().upper()
        if not serial:
            return {"ok": False, "error": "volume_serial required", "queued": False}
        # Opt back in: clear the auto-SHA opt-out so verification runs.
        self.catalog.set_drive_skip_auto_sha(serial, False)
        v_name = self._resolve_display_name(serial)

        targets = {str(s).strip().upper() for s in (target_serials or []) if str(s).strip()}
        targets.add(serial)

        def run_verify() -> Dict[str, Any]:
            findings = self._analyze_now(
                target_serials=targets,
                ignore_skip_flag=bool(ignore_skip_flag),
                progress_cb=self.set_progress,
            )
            return {"stats": findings.to_dict()["stats"]}

        with self.lock:
            if self.busy:
                self.scan_queue = [
                    q for q in self.scan_queue
                    if not (q.get("volume_serial") == serial and q.get("task_type") == "verify_sha")
                ]
                item = {
                    "id": self._next_queue_id,
                    "volume_serial": serial,
                    "task_type": "verify_sha",
                    "display_name": v_name,
                    "label": v_name,
                    "path": "",
                    "status": "queued",
                    "queued_at": time.time(),
                }
                self._next_queue_id += 1
                self.scan_queue.append(item)
                self._persist_scan_queue()
                return {
                    "ok": True,
                    "queued": True,
                    "position": len(self.scan_queue),
                    "id": item["id"],
                    "volume_serial": serial,
                }
            self.busy = True
            self.last_error = ""
            self.last_result = None
            self.last_action = f"verify_sha:{serial}"
            self.percent = 0.0
            self.stage = "Verifying SHA-256..."
            self.detail = ""
            self.cancel_event.clear()
            self.pause_event.clear()
            now_started = time.time()
            self.job_started_at = now_started
            self.active_scan = {
                "id": self._next_queue_id,
                "volume_serial": serial,
                "display_name": v_name,
                "letter": "",
                "path": "",
                "started_at": now_started,
                "initial_eta_sec": 60.0,
                "adaptive_max_sec": 3600.0,
                "status": "scanning",
                "task_type": "verify_sha",
            }
            self.current_job = {
                "job_type": "verify_sha",
                "volume_serial": serial,
                "display_name": v_name,
            }
            self._next_queue_id += 1

        def job() -> None:
            try:
                run_verify()
            finally:
                was_paused = self.pause_event.is_set()
                with self.lock:
                    self.active_scan = None
                    self.current_job = {}
                    self.job_started_at = None
                    if was_paused:
                        self.busy = False
                if not was_paused:
                    self._process_scan_queue(release_if_empty=True)

        threading.Thread(target=job, daemon=True).start()
        return {"ok": True, "queued": False, "volume_serial": serial}

    # -- AI bridge --------------------------------------------------------
    def require_findings(self) -> RadarFindings:
        if self.findings is None:
            raise RuntimeError("Run Analyze Fleet first to generate radar findings.")
        return self.findings

    def _pick_report_folder(self, title: str = "Select folder for DriveRadar report bundle") -> Optional[str]:
        """Open a native folder picker (tkinter.filedialog.askdirectory)."""
        if self.dialog_dispatcher:
            return self.dialog_dispatcher.request_dialog("folder", title=title)
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except Exception:
                pass
            try:
                chosen = filedialog.askdirectory(parent=root, title=title)
            finally:
                try:
                    root.destroy()
                except Exception:
                    pass
            return os.path.abspath(chosen) if chosen else None
        except Exception:
            return None

    def start_export_brief(
        self,
        output_path: Optional[str] = None,
        use_dialog: bool = False,
        mode: str = "summary",
        choose_folder: bool = False,
        output_dir: Optional[str] = None,
    ):
        """Export the per-drive multi-file AI report bundle (summary or detailed)."""
        findings = self.require_findings()
        mode = (mode or "summary").strip().lower()
        if mode not in ("summary", "detailed"):
            raise ValueError(f"Unsupported report mode: {mode}")
        target_dir = (output_dir or "").strip() or None
        if choose_folder and not target_dir:
            target_dir = self._pick_report_folder()
            if not target_dir:
                return {"cancelled": True}
        res = ai_bridge.export_brief_bundle(
            self.engine,
            findings,
            mode=mode,
            output_dir=target_dir,
            app_dir=self.app_dir,
            calendar=self.settings.get("calendar", "shamsi"),
        )
        self.last_brief_dir = res["output_dir"]
        self.last_brief_main_file = res["main_file"]
        self.last_brief_files = res["files"]
        self.last_brief_path = res["main_file"]
        return res

    def get_brief_preview(self, mode: str = "summary") -> Dict[str, Any]:
        """Return the compact summary brief text (used by Copy Brief)."""
        findings = self.require_findings()
        mode = (mode or "summary").strip().lower()
        if mode == "detailed":
            text = ai_bridge.build_detailed_overview(
                self.engine, findings, calendar=self.settings.get("calendar", "shamsi")
            )
            return {"text": text, "path": self.last_brief_main_file or "", "mode": mode}
        if (
            self.last_brief_main_file
            and os.path.basename(self.last_brief_main_file) == "00_Fleet_Summary_AI_Brief.txt"
            and os.path.isfile(self.last_brief_main_file)
        ):
            try:
                with open(self.last_brief_main_file, "r", encoding="utf-8", errors="replace") as fh:
                    return {"text": fh.read(), "path": self.last_brief_main_file, "mode": "summary"}
            except OSError:
                pass
        text = ai_bridge.build_summary_fleet_brief(
            self.engine, findings, calendar=self.settings.get("calendar", "shamsi")
        )
        return {"text": text, "path": self.last_brief_main_file or "", "mode": "summary"}

    def get_brief_text(self) -> str:
        return self.get_brief_preview("summary")["text"]

    def get_brief_reveal_path(self) -> str:
        for p in (self.last_brief_main_file, self.last_brief_dir):
            if p and os.path.exists(win_long_path(p)):
                return p
        raise RuntimeError("No report bundle has been exported yet.")

    def import_ai_plan(self, text: Optional[str] = None, path: Optional[str] = None) -> Dict:
        findings = self.require_findings()
        if path:
            with open(path, "r", encoding="utf-8-sig") as f:
                text = f.read()
        if not text or not text.strip():
            raise AIPlanError("Paste DriveRadar Plan JSON or upload a plan file first.")
        result = ai_bridge.import_ai_plan(text, self.engine, findings)
        self.ai_validation = result
        return result.to_dict()

    def enqueue_ai_actions(self) -> Dict:
        if self.ai_validation is None or not self.ai_validation.safe_actions:
            raise RuntimeError("No validated safe actions available. Import an AI plan first.")
        return self.orchestrator.enqueue_actions(self.ai_validation.safe_actions)

    # -- orchestration actions -------------------------------------------
    def start_batch(self, batch_id: int):
        def job():
            return self.orchestrator.execute_batch(
                batch_id, progress_cb=self.set_progress, cancel_event=self.cancel_event
            )

        self._run_bg(
            job,
            action_name=f"batch:{batch_id}",
            current_job={"job_type": "batch", "batch_id": batch_id, "display_name": f"Batch #{batch_id}"},
        )

    def start_undo(self, manifest_path: str):
        def job():
            return self.orchestrator.undo_manifest(manifest_path, progress_cb=self.set_progress)

        self._run_bg(
            job,
            action_name="undo",
            current_job={"job_type": "undo", "display_name": "Undo Quarantine"},
        )

    def start_ffprobe(self):
        findings = self.require_findings()
        if not findings.suspected_collisions:
            raise RuntimeError("No suspected trimmed clips or camera collisions to probe.")
        if not find_ffprobe():
            raise RuntimeError("ffprobe.exe was not found. Place ffprobe.exe next to DriveRadar or add it to PATH.")

        def job():
            count = self.engine.enrich_collisions_with_ffprobe(findings)
            return {"probed": count, "collisions": findings.to_dict()["suspected_collisions"]}

        self._run_bg(
            job,
            action_name="ffprobe",
            current_job={"job_type": "ffprobe", "display_name": "FFprobe"},
        )

    def start_export_csv(self, path: Optional[str] = None) -> Dict:
        findings = self.require_findings()
        if not path and self.dialog_dispatcher:
            path = self.dialog_dispatcher.request_dialog(
                "save_csv", title="Save DriveRadar CSV Report",
                initialfile="DriveRadar_Report.csv",
            )
            if not path:
                return {"cancelled": True}
        if not path:
            raise ValueError("Output CSV path is required.")
        out = export_findings_csv(findings, path)
        return {"path": out}

    # -- live drive / queue payloads -------------------------------------
    def save_drive_map_file(self, serial: str, calendar: Optional[str] = None) -> str:
        """Render a drive's ASCII tree map and persist it as a utf-8-sig .txt file.

        Returns the absolute path of the saved map file.
        """
        serial = (serial or "").strip().upper()
        cal = calendar or self.settings.get("calendar", "shamsi")
        display_name = self._resolve_display_name(serial)
        return self.engine.save_drive_map_file(serial, calendar=cal, display_name=display_name)

    def sync_drive_map_files(self, force: bool = False) -> List[str]:
        """Ensure every drive in SQLite with a stored tree map has its .txt file in ``maps/``."""
        cal = self.settings.get("calendar", "shamsi")
        os.makedirs(self.maps_dir, exist_ok=True)
        existing_files: Set[str] = set()
        if not force:
            try:
                existing_files = set(os.listdir(self.maps_dir))
            except OSError:
                existing_files = set()

        written: List[str] = []
        for d in self.catalog.list_drives():
            serial = str(d.get("volume_serial") or "").strip().upper()
            if not serial:
                continue
            if not d.get("tree_map"):
                continue
            serial_short = f"{serial[:4]}-{serial[4:8]}" if len(serial) == 8 else serial
            suffix = f"_{serial_short}.txt"
            if not force and any(fn.startswith("Map_") and fn.endswith(suffix) for fn in existing_files):
                continue
            try:
                written.append(self.save_drive_map_file(serial, calendar=cal))
            except Exception:
                pass
        return written

    def build_drives_payload(self, live: Optional[List[drive_identity.DriveInfo]] = None) -> Dict:
        if live is None:
            try:
                live = drive_identity.list_drives()
            except Exception:
                live = []
        try:
            self.orchestrator.map_connected(live, auto_register=False, bind_pending_label=True)
        except Exception:
            pass
        connected_map = {d.volume_serial.upper(): d for d in live}
        catalog_drives = {d["volume_serial"].upper(): d for d in self.catalog.list_drives()}
        fleet_rows = self.orchestrator.get_fleet()
        fleet_serials = {str(r["volume_serial"]).upper() for r in fleet_rows if r.get("volume_serial")}
        busy_scan = set()
        with self.lock:
            busy_scan = set(self.scanning_serials)

        cards: List[Dict] = []
        seen_serials = set()

        def make_full_card(serial: str, fleet_row: Optional[Dict], cat: Optional[Dict]) -> Dict:
            serial = serial.upper()
            seen_serials.add(serial)
            conn = connected_map.get(serial)
            online = conn is not None
            label = (conn.label if conn else "") or (fleet_row.get("label") if fleet_row else "") or (cat.get("label") if cat else "") or ""
            display_name = (fleet_row.get("display_name") if fleet_row else "") or label or ""
            total = int(conn.total_bytes) if online and conn else int((cat or {}).get("total_bytes", 0) or (fleet_row or {}).get("total_bytes", 0) or 0)
            free = int(conn.free_bytes) if online and conn else int((cat or {}).get("free_bytes", 0) or (fleet_row or {}).get("free_bytes", 0) or 0)
            used = max(0, total - free)
            used_pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
            last_scan = (cat or {}).get("last_scan_at") or (fleet_row or {}).get("last_scan_at") or ""
            file_count = int((cat or {}).get("file_count", 0) or (fleet_row or {}).get("file_count", 0) or 0)
            indexed_bytes = int((cat or {}).get("total_indexed_bytes", 0) or (fleet_row or {}).get("total_indexed_bytes", 0) or 0)
            dtype = (
                (conn.drive_type if online and conn else None)
                or (cat or {}).get("drive_type", "")
                or (fleet_row or {}).get("drive_type", "")
                or "removable"
            )
            last_scan_duration = float((cat or {}).get("last_scan_duration_sec", 0.0) or 0.0)
            est = self.catalog.estimate_scan_duration(serial, used_bytes=used, drive_type=dtype)
            try:
                _checkpoint = json.loads((cat or {}).get("checkpoint_json") or "{}")
                _paused_pct = float(_checkpoint.get("percent", 0.0) or 0.0)
            except Exception:
                _paused_pct = 0.0
            db_info = self.catalog.get_drive_db_info(serial) if cat is not None else {
                "db_path": "",
                "db_filename": "",
                "db_size_bytes": 0,
                "db_size_fmt": "0 B",
            }
            return {
                "volume_serial": serial,
                "serial_short": serial[:4] + "-" + serial[4:8] if len(serial) == 8 else serial,
                "display_name": display_name,
                "label": label,
                "mount_point": conn.mount_point if online and conn else ((cat or {}).get("root_path") or ""),
                "letter": conn.letter if online and conn else "",
                "online": online,
                "in_fleet": fleet_row is not None,
                "indexed": cat is not None,
                "scanning": serial in busy_scan,
                "drive_type": dtype,
                "filesystem": (conn.filesystem if online and conn else (cat or {}).get("filesystem", "")),
                "total_bytes": total,
                "free_bytes": free,
                "used_bytes": used,
                "used_pct": used_pct,
                "total_fmt": format_size(total),
                "free_fmt": format_size(free),
                "used_fmt": format_size(used),
                "last_scan_at": last_scan,
                "last_scan_duration_sec": last_scan_duration,
                "last_scan_duration_fmt": format_duration(last_scan_duration) if last_scan_duration > 0 else "",
                "file_count": file_count,
                "total_indexed_bytes": indexed_bytes,
                "total_indexed_fmt": format_size(indexed_bytes),
                "estimated_sec": est["estimated_sec"],
                "estimated_fmt": est["estimated_fmt"],
                "eta_source": est["source"],
                "has_tree_map": bool((cat or {}).get("tree_map")),
                "quick_hashed_count": int((cat or {}).get("quick_hashed_count", 0) or 0),
                "full_sha_count": int((cat or {}).get("full_sha_count", 0) or 0),
                "scan_errors_count": len((cat or {}).get("scan_errors", []) or []),
                "scan_state": (cat or {}).get("scan_state", "complete"),
                "paused_pct": round(_paused_pct, 1),
                "skip_auto_sha": int((cat or {}).get("skip_auto_sha", 0) or 0),
                "db_path": db_info["db_path"],
                "db_filename": db_info["db_filename"],
                "db_size_bytes": db_info["db_size_bytes"],
                "db_size_fmt": db_info["db_size_fmt"],
            }

        for fr in fleet_rows:
            serial = (fr.get("volume_serial") or "").upper()
            if not serial:
                cards.append(
                    {
                        "volume_serial": "",
                        "serial_short": "",
                        "display_name": fr.get("display_name", ""),
                        "label": "",
                        "mount_point": "",
                        "letter": "",
                        "online": False,
                        "pending_registration": True,
                        "in_fleet": True,
                        "indexed": False,
                        "scanning": False,
                        "drive_type": "",
                        "filesystem": "",
                        "total_bytes": 0,
                        "free_bytes": 0,
                        "used_bytes": 0,
                        "used_pct": 0.0,
                        "total_fmt": "0 B",
                        "free_fmt": "0 B",
                        "used_fmt": "0 B",
                        "last_scan_at": "",
                        "file_count": 0,
                        "total_indexed_bytes": 0,
                        "total_indexed_fmt": "0 B",
                        "has_tree_map": False,
                        "quick_hashed_count": 0,
                        "full_sha_count": 0,
                        "scan_errors_count": 0,
                        "skip_auto_sha": 0,
                        "db_path": "",
                        "db_filename": "",
                        "db_size_bytes": 0,
                        "db_size_fmt": "0 B",
                    }
                )
                continue
            cards.append(make_full_card(serial, fr, catalog_drives.get(serial)))

        # Connected drives not registered/scanned yet -> discovered cards.
        for d in live:
            serial = d.volume_serial.upper()
            if serial in seen_serials:
                continue
            cards.append(make_full_card(serial, None, catalog_drives.get(serial)))

        # Indexed drives not in fleet (defensive).
        for serial, cat in catalog_drives.items():
            if serial not in seen_serials:
                cards.append(make_full_card(serial, None, cat))

        # Online first, then fleet order.
        cards.sort(key=lambda c: (0 if c.get("online") else 1, 0 if c.get("indexed") else 1, (c.get("display_name") or c.get("letter") or c.get("volume_serial") or "").lower()))
        progress = self.orchestrator.get_fleet_progress(live)
        return {
            "drives": cards,
            "connected_serials": sorted(connected_map.keys()),
            "fleet_progress": progress,
            "fleet": fleet_rows,
            "server_time": time.time(),
        }

    def build_queue_payload(self, live: Optional[List[drive_identity.DriveInfo]] = None) -> Dict:
        if live is None:
            try:
                live = drive_identity.list_drives()
            except Exception:
                live = []
        batches = self.orchestrator.get_batches(connected=live)
        return {
            "batches": batches,
            "connected_serials": [d.volume_serial.upper() for d in live],
            "fleet_progress": self.orchestrator.get_fleet_progress(live),
            "status": self.get_status(),
        }

    def serialize_findings(self) -> Dict:
        if self.findings is None:
            return {
                "generated_at": "",
                "stats": {
                    "drive_count": len(self.catalog.list_drives()),
                    "file_count": 0,
                    "total_indexed_bytes": 0,
                    "total_indexed_fmt": "0 B",
                    "duplicate_clusters": 0,
                    "verified_duplicate_clusters": 0,
                    "reclaimable_bytes": 0,
                    "reclaimable_fmt": "0 B",
                    "unique_collect_assets": 0,
                    "suspected_collisions": 0,
                    "single_copy_folders": 0,
                    "unverified_clusters": 0,
                },
                "drives": [],
                "clusters": [],
                "unique_collect_assets": [],
                "suspected_collisions": [],
                "single_copy_folders": [],
                "unverified_clusters": [],
                "errors": [],
                "ai_validation": None,
            }
        out = self.findings.to_dict()
        out["ai_validation"] = self.ai_validation.to_dict() if self.ai_validation else None
        out["last_brief_path"] = self.last_brief_path
        out["last_brief_dir"] = self.last_brief_dir
        out["last_brief_main_file"] = self.last_brief_main_file
        out["last_brief_files"] = list(self.last_brief_files or [])
        return out


def reveal_path_in_explorer(fp: str) -> None:
    """Open Windows Explorer at ``fp`` (folder) or select the file."""
    if os.name == "nt":
        norm_fp = os.path.normpath(os.path.abspath(fp))
        if os.path.isdir(win_long_path(fp)):
            subprocess.Popen(["explorer.exe", norm_fp])
        else:
            subprocess.Popen(["explorer.exe", f"/select,{norm_fp}"])
    else:
        target = fp if os.path.isdir(fp) else os.path.dirname(fp)
        subprocess.Popen(["xdg-open", target])


def make_handler(ctrl: AppController):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj: Any, code: int = 200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, data: bytes, ctype: str, code: int = 200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> Dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _serve_ui_file(self, rel_name: str):
            ctrl.last_ping = time.time()
            ui_dir = os.path.join(ctrl.bundle_dir, "ui")
            safe_name = os.path.basename(rel_name or "index.html") or "index.html"
            fpath = os.path.join(ui_dir, safe_name)
            if not os.path.isfile(fpath):
                self.send_error(404)
                return
            ext = os.path.splitext(safe_name)[1].lower()
            ctypes = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
                ".json": "application/json; charset=utf-8",
                ".woff2": "font/woff2",
                ".ttf": "font/ttf",
            }
            with open(fpath, "rb") as f:
                data = f.read()
            self._send_bytes(data, ctypes.get(ext, "application/octet-stream"))

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path in ("/", "/index.html"):
                return self._serve_ui_file("index.html")
            if path.startswith("/ui/"):
                return self._serve_ui_file(path[len("/ui/"):])
            if path.startswith("/static/"):
                return self._serve_ui_file(path[len("/static/"):])
            if path.startswith("/fonts/"):
                fname = os.path.basename(path)
                fpath = os.path.join(ctrl.app_dir, "fonts", fname)
                if os.path.isfile(fpath):
                    ctype = "font/woff2" if fname.endswith(".woff2") else "font/ttf"
                    with open(fpath, "rb") as f:
                        return self._send_bytes(f.read(), ctype)
                self.send_error(404)
                return

            try:
                ctrl.last_ping = time.time()
                if path == "/api/ping":
                    ctrl.last_ping = time.time()
                    return self._send_json({"ok": True, "version": APP_VERSION})
                if path == "/api/status":
                    return self._send_json(ctrl.get_status())
                if path == "/api/settings":
                    return self._send_json(ctrl.get_settings())
                if path == "/api/drives":
                    return self._send_json(ctrl.build_drives_payload())
                if path == "/api/queue":
                    return self._send_json(ctrl.build_queue_payload())
                if path == "/api/poll":
                    try:
                        live = drive_identity.list_drives()
                    except Exception:
                        live = []
                    return self._send_json(
                        {
                            "drives": ctrl.build_drives_payload(live),
                            "queue": ctrl.build_queue_payload(live),
                            "status": ctrl.get_status(),
                            "settings": ctrl.get_settings(),
                        }
                    )
                if path == "/api/findings":
                    return self._send_json(ctrl.serialize_findings())
                if path == "/api/scan-history":
                    return self._send_json({"history": ctrl.catalog.get_scan_history(limit=30)})
                if path == "/api/drive-map":
                    serial = (qs.get("serial") or [""])[0]
                    calendar = (qs.get("calendar") or [ctrl.settings.get("calendar", "shamsi")])[0]
                    tree_text = ctrl.engine.render_drive_map(serial, calendar=calendar)
                    try:
                        map_path = ctrl.save_drive_map_file(serial, calendar=calendar)
                    except Exception:
                        map_path = ""
                    return self._send_json({"tree_map": tree_text, "file_path": map_path})
                if path == "/api/undo/list":
                    return self._send_json({"manifests": ctrl.orchestrator.list_manifests()})
                if path == "/api/ai/brief-text":
                    prev = ctrl.get_brief_preview("summary")
                    return self._send_json({"text": prev["text"], "path": prev["path"]})
                if path == "/api/ai/brief-preview":
                    mode = (qs.get("mode") or ["summary"])[0]
                    return self._send_json(ctrl.get_brief_preview(mode))
                if path == "/api/ffprobe/status":
                    return self._send_json({"available": bool(find_ffprobe())})
                if path == "/api/db/stats":
                    return self._send_json(ctrl.get_db_stats())
                self.send_error(404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, code=400)

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                ctrl.last_ping = time.time()
                data = self._read_json()
                if path == "/api/browse-folder":
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("Native dialog dispatcher is not available.")
                    p = ctrl.dialog_dispatcher.request_dialog(
                        "folder", title=data.get("title", "Select folder")
                    )
                    return self._send_json({"path": p})
                if path == "/api/browse-plan":
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("Native dialog dispatcher is not available.")
                    p = ctrl.dialog_dispatcher.request_dialog(
                        "open_plan", title=data.get("title", "Select AI Plan JSON")
                    )
                    return self._send_json({"path": p})
                if path == "/api/browse-manifest":
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("Native dialog dispatcher is not available.")
                    p = ctrl.dialog_dispatcher.request_dialog(
                        "open_json", title=data.get("title", "Select undo manifest")
                    )
                    return self._send_json({"path": p})
                if path == "/api/settings":
                    return self._send_json(ctrl.update_settings(data))
                if path == "/api/fleet/register":
                    res = ctrl.orchestrator.register_drive(
                        data.get("display_name", ""),
                        volume_serial=data.get("volume_serial"),
                        label=data.get("label", ""),
                        total_bytes=int(data.get("total_bytes", 0) or 0),
                        free_bytes=int(data.get("free_bytes", 0) or 0),
                    )
                    reg_serial = str(res.get("volume_serial") or "").strip().upper()
                    if reg_serial:
                        try:
                            ctrl.catalog.rename_drive_shard(reg_serial, data.get("display_name", ""))
                        except Exception:
                            pass
                        cat_d = ctrl.catalog.get_drive(reg_serial)
                        if cat_d and cat_d.get("tree_map"):
                            try:
                                ctrl.save_drive_map_file(reg_serial)
                            except Exception:
                                pass
                    return self._send_json({"ok": True, "drive": res})
                if path == "/api/fleet/bind":
                    serial = data.get("volume_serial", "")
                    label = data.get("label", "")
                    total = int(data.get("total_bytes", 0) or 0)
                    free = int(data.get("free_bytes", 0) or 0)
                    try:
                        for d in drive_identity.list_drives():
                            if d.volume_serial.upper() == str(serial).upper():
                                label = d.label or label
                                total = d.total_bytes
                                free = d.free_bytes
                                break
                    except Exception:
                        pass
                    res = ctrl.orchestrator.bind_drive(
                        data.get("display_name", ""), serial, label=label,
                        total_bytes=total, free_bytes=free,
                    )
                    bound_serial = str(res.get("volume_serial") or serial or "").strip().upper()
                    if bound_serial:
                        try:
                            ctrl.catalog.rename_drive_shard(bound_serial, data.get("display_name", ""))
                        except Exception:
                            pass
                        cat_d = ctrl.catalog.get_drive(bound_serial)
                        if cat_d and cat_d.get("tree_map"):
                            try:
                                ctrl.save_drive_map_file(bound_serial)
                            except Exception:
                                pass
                    return self._send_json({"ok": True, "drive": res})
                if path == "/api/scan/start":
                    res = ctrl.start_scan(
                        path=data.get("path"),
                        volume_serial=data.get("volume_serial"),
                        resume=bool(data.get("resume", False)),
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/analyze/start":
                    ctrl.start_analyze()
                    return self._send_json({"ok": True})
                if path == "/api/cancel":
                    ctrl.cancel_event.set()
                    return self._send_json({"ok": True})
                if path == "/api/pause":
                    return self._send_json(ctrl.pause())
                if path == "/api/resume":
                    return self._send_json(ctrl.resume(volume_serial=data.get("volume_serial")))
                if path == "/api/pause/discard":
                    return self._send_json(ctrl.discard_paused(clear_queue=bool(data.get("clear_queue", False))))
                if path == "/api/verify-sha/start":
                    return self._send_json(ctrl.start_verify_sha(data.get("volume_serial", "")))
                if path == "/api/drives/toggle-auto-sha":
                    ctrl.catalog.set_drive_skip_auto_sha(
                        data.get("volume_serial", ""), bool(data.get("skip_auto_sha", False))
                    )
                    return self._send_json({"ok": True, "volume_serial": str(data.get("volume_serial", "")).upper()})
                if path == "/api/drives/delete-catalog":
                    res = ctrl.delete_drive_catalog(data.get("volume_serial", ""))
                    return self._send_json(res)
                if path == "/api/db/vacuum":
                    if ctrl.busy:
                        raise RuntimeError("Another operation is already running.")
                    res = ctrl.catalog.vacuum_all()
                    return self._send_json(res)
                if path == "/api/scan-queue/reorder":
                    qid = data.get("id")
                    direction = data.get("direction")
                    with ctrl.lock:
                        idx = next((i for i, q in enumerate(ctrl.scan_queue) if q.get("id") == qid), None)
                        if idx is None or direction not in ("up", "down"):
                            raise ValueError("queue item not found or invalid direction")
                        target = idx - 1 if direction == "up" else idx + 1
                        if not 0 <= target < len(ctrl.scan_queue):
                            raise ValueError("cannot move further in the queue")
                        ctrl.scan_queue[idx], ctrl.scan_queue[target] = (
                            ctrl.scan_queue[target],
                            ctrl.scan_queue[idx],
                        )
                        ctrl._persist_scan_queue()
                    return self._send_json({"ok": True, "scan_queue": ctrl.scan_queue})
                if path == "/api/scan-queue/remove":
                    qid = data.get("id")
                    with ctrl.lock:
                        ctrl.scan_queue = [q for q in ctrl.scan_queue if q.get("id") != qid]
                        ctrl._persist_scan_queue()
                    return self._send_json({"ok": True, "scan_queue": ctrl.scan_queue})
                if path == "/api/scan-queue/clear":
                    cancel_active = bool(data.get("cancel_active", False))
                    with ctrl.lock:
                        ctrl.scan_queue.clear()
                        ctrl._persist_scan_queue()
                        if cancel_active:
                            ctrl.cancel_event.set()
                    return self._send_json({"ok": True})
                if path == "/api/ai/export-brief":
                    res = ctrl.start_export_brief(
                        output_path=data.get("path"),
                        use_dialog=bool(data.get("use_dialog", False)),
                        mode=str(data.get("mode", "summary") or "summary"),
                        choose_folder=bool(data.get("choose_folder", False)),
                        output_dir=data.get("output_dir"),
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/ai/reveal-brief":
                    fp = ctrl.get_brief_reveal_path()
                    reveal_path_in_explorer(fp)
                    return self._send_json({"ok": True, "path": fp})
                if path == "/api/ai/import-plan":
                    res = ctrl.import_ai_plan(text=data.get("text"), path=data.get("path"))
                    return self._send_json({"ok": True, **res})
                if path == "/api/queue/enqueue":
                    res = ctrl.enqueue_ai_actions()
                    return self._send_json({"ok": True, **res})
                if path == "/api/queue/start":
                    batch_id = int(data.get("batch_id"))
                    ctrl.start_batch(batch_id)
                    return self._send_json({"ok": True})
                if path == "/api/undo/run":
                    ctrl.start_undo(data.get("path", ""))
                    return self._send_json({"ok": True})
                if path == "/api/ffprobe/run":
                    ctrl.start_ffprobe()
                    return self._send_json({"ok": True})
                if path == "/api/csv/export":
                    res = ctrl.start_export_csv(path=data.get("path"))
                    return self._send_json({"ok": True, **res})
                if path == "/api/open-explorer":
                    fp = data.get("path", "")
                    if fp and os.path.normcase(os.path.abspath(fp)) == os.path.normcase(os.path.abspath(ctrl.maps_dir)):
                        try:
                            ctrl.sync_drive_map_files(force=False)
                        except Exception:
                            pass
                    if fp and os.path.normcase(os.path.abspath(fp)) == os.path.normcase(os.path.abspath(ctrl.catalog.catalogs_dir)):
                        os.makedirs(ctrl.catalog.catalogs_dir, exist_ok=True)
                    if not fp or not os.path.exists(win_long_path(fp)):
                        raise RuntimeError("Path not found on this system.")
                    reveal_path_in_explorer(fp)
                    return self._send_json({"ok": True})
                if path == "/api/save-text":
                    text = data.get("text", "")
                    title = data.get("title", "Save tree map as…")
                    initialfile = data.get("initialfile", "Map.txt")
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("Native dialog dispatcher is not available.")
                    p = ctrl.dialog_dispatcher.request_dialog(
                        "save_brief", title=title, initialfile=initialfile
                    )
                    if not p:
                        return self._send_json({"cancelled": True})
                    with open(p, "w", encoding="utf-8-sig", newline="") as f:
                        f.write(text)
                    return self._send_json({"ok": True, "path": p})
                if path == "/api/shutdown":
                    ctrl.prepare_shutdown()
                    return self._send_json({"ok": True})
                self.send_error(404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, code=400)

    return Handler


class ReusableThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def find_app_browser() -> Optional[str]:
    if os.name == "nt":
        candidates = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
    for cmd in ("msedge", "google-chrome", "chromium", "chromium-browser", "brave-browser"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def launch_desktop_window(url: str, ctrl: AppController, dispatcher: DialogDispatcher):
    browser = find_app_browser()
    if browser:
        profile_dir = os.path.join(tempfile.gettempdir(), "DriveRadar_AppProfile_v3")
        os.makedirs(profile_dir, exist_ok=True)
        cmd = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1380,900",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        try:
            spawn_t0 = time.time()
            proc = subprocess.Popen(cmd)

            def watch_browser():
                proc.wait()
                alive_sec = time.time() - spawn_t0
                # If an existing Edge/Chrome process already holds the profile,
                # the new process delegates via IPC and exits in <3s; let the
                # 90s heartbeat_watchdog manage lifecycle in that case.
                if alive_sec < 3.0:
                    return
                time.sleep(1.5)
                if not ctrl.busy and (time.time() - ctrl.last_ping) > 4.0:
                    ctrl.shutdown_requested.set()
                    dispatcher.shutdown_event.set()

            threading.Thread(target=watch_browser, daemon=True).start()
            return
        except Exception:
            pass
    webbrowser.open(url)


def main():
    dispatcher = DialogDispatcher()
    ctrl = AppController(dialog_dispatcher=dispatcher)

    def shutdown_hook():
        ctrl.prepare_shutdown()

    atexit.register(shutdown_hook)
    try:
        signal.signal(signal.SIGTERM, lambda *args: shutdown_hook())
        signal.signal(signal.SIGINT, lambda *args: shutdown_hook())
    except (AttributeError, ValueError, OSError):
        pass

    server = ReusableThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctrl))
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    try:
        print(f"DriveRadar v{APP_VERSION} running at {url}")
    except Exception:
        pass

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    def heartbeat_watchdog():
        time.sleep(20)
        while not ctrl.shutdown_requested.is_set():
            time.sleep(5)
            if not ctrl.busy and (time.time() - ctrl.last_ping) > 90.0:
                ctrl.shutdown_requested.set()
                dispatcher.shutdown_event.set()
                break

    threading.Thread(target=heartbeat_watchdog, daemon=True).start()
    ctrl.last_ping = time.time()
    launch_desktop_window(url, ctrl, dispatcher)

    try:
        dispatcher.run_main_loop()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
