# -*- coding: utf-8 -*-
"""DriveRadar v3.0 - Entry Point.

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
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from typing import Any, Dict, List, Optional

from radar_core import __version__ as CORE_VERSION
from radar_core import ai_bridge, drive_identity
from radar_core.ai_bridge import AIPlanError, PlanValidationResult
from radar_core.orchestrator import Orchestrator
from radar_core.radar_engine import (
    DEFAULT_LARGE_FOLDER_BYTES,
    RadarEngine,
    RadarFindings,
    export_findings_csv,
    find_ffprobe,
    format_duration,
    format_size,
    win_long_path,
)

APP_VERSION = "3.0.3"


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
    if os.path.isfile(old_db) and not os.path.isfile(new_db):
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

        self._load_settings()

        # Auto-restore radar findings from the existing catalog on startup so
        # reopening the app shows the previous analysis without a manual click.
        try:
            if self.catalog.list_drives():
                self._analyze_now()
        except Exception:
            self.findings = None

    # -- settings ---------------------------------------------------------
    def _load_settings(self) -> None:
        self.settings = {
            "language": self.catalog.get_setting("language", "fa") or "fa",
            "calendar": self.catalog.get_setting("calendar", "shamsi") or "shamsi",
            "large_folder_gb": float(
                self.catalog.get_setting("large_folder_gb", str(DEFAULT_LARGE_FOLDER_BYTES / (1024 ** 3)))
                or 50
            ),
            "include_hidden_scan": False,
        }

    def get_settings(self) -> Dict:
        return {
            "language": self.settings.get("language", "fa"),
            "calendar": self.settings.get("calendar", "shamsi"),
            "large_folder_gb": float(self.settings.get("large_folder_gb", 50.0)),
            "version": APP_VERSION,
            "app_dir": self.app_dir,
            "maps_dir": self.maps_dir,
        }

    def update_settings(self, data: Dict[str, Any]) -> Dict:
        if "language" in data and data["language"] in ("fa", "en"):
            self.settings["language"] = data["language"]
            self.catalog.set_setting("language", data["language"])
        if "calendar" in data and data["calendar"] in ("shamsi", "gregorian"):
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
        return self.get_settings()

    # -- background job handling -----------------------------------------
    def set_progress(self, stage: str, percent: float, detail: str = ""):
        with self.lock:
            self.stage = stage
            self.percent = max(0.0, min(100.0, float(percent or 0.0)))
            self.detail = detail

    def get_status(self) -> Dict:
        with self.lock:
            return {
                "busy": self.busy,
                "stage": self.stage,
                "percent": self.percent,
                "detail": self.detail,
                "last_error": self.last_error,
                "last_result": self.last_result,
                "last_action": self.last_action,
                "version": APP_VERSION,
                "scanning_serials": sorted(self.scanning_serials),
            }

    def _run_bg(self, fn, action_name: str = ""):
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
            self.cancel_event.clear()

        def wrapper():
            try:
                res = fn()
                with self.lock:
                    self.last_result = res
            except Exception as exc:
                with self.lock:
                    self.last_error = str(exc)
            finally:
                with self.lock:
                    self.busy = False
                    self.scanning_serials.discard(action_name.replace("scan:", ""))

        threading.Thread(target=wrapper, daemon=True).start()

    # -- scanning & analysis ---------------------------------------------
    def _analyze_now(self, progress_cb=None) -> RadarFindings:
        threshold_gb = float(self.settings.get("large_folder_gb", 50.0))
        threshold_bytes = int(threshold_gb * (1024 ** 3))
        try:
            live = drive_identity.list_drives()
        except Exception:
            live = []
        findings = self.engine.analyze_fleet(
            online_drives=live,
            large_folder_threshold=threshold_bytes,
            cancel_event=self.cancel_event,
            progress_cb=progress_cb,
        )
        self.findings = findings
        return findings

    def start_scan(self, path: Optional[str] = None, volume_serial: Optional[str] = None):
        try:
            live = drive_identity.list_drives()
        except Exception:
            live = []
        drive_info = None
        scan_path = path
        if volume_serial:
            for d in live:
                if d.volume_serial.upper() == str(volume_serial).upper():
                    drive_info = d
                    scan_path = d.mount_point
                    break
            if scan_path is None:
                cat = self.catalog.get_drive(str(volume_serial).upper())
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

        def job():
            with self.lock:
                self.scanning_serials.add(serial)
            calendar = self.settings.get("calendar", "shamsi")
            res = self.engine.index_drive(
                scan_path,
                calendar=calendar,
                drive_info=drive_info,
                cancel_event=self.cancel_event,
                progress_cb=self.set_progress,
            )
            if res.get("cancelled"):
                return res
            self.orchestrator.record_scan(
                serial,
                display_name=drive_info.label or None,
                label=drive_info.label or "",
                total_bytes=drive_info.total_bytes,
                free_bytes=drive_info.free_bytes,
                file_count=res.get("file_count", 0),
                total_indexed_bytes=res.get("total_bytes", 0),
            )
            findings = self._analyze_now(progress_cb=self.set_progress)
            try:
                self.save_drive_map_file(serial, calendar=calendar)
            except Exception:
                pass
            out = dict(res)
            out["findings_stats"] = findings.to_dict()["stats"]
            return out

        self._run_bg(job, action_name=f"scan:{serial}")
        return {"ok": True, "volume_serial": serial, "path": scan_path}

    def start_analyze(self):
        def job():
            findings = self._analyze_now(progress_cb=self.set_progress)
            return {"stats": findings.to_dict()["stats"]}

        self._run_bg(job, action_name="analyze")

    # -- AI bridge --------------------------------------------------------
    def require_findings(self) -> RadarFindings:
        if self.findings is None:
            raise RuntimeError("Run Analyze Fleet first to generate radar findings.")
        return self.findings

    def start_export_brief(self, output_path: Optional[str] = None, use_dialog: bool = False):
        findings = self.require_findings()
        if not output_path and use_dialog and self.dialog_dispatcher:
            output_path = self.dialog_dispatcher.request_dialog(
                "save_brief", title="Save DriveRadar AI Brief",
                initialfile="DriveRadar_AI_Brief.txt",
            )
            if not output_path:
                return {"cancelled": True}
        res = ai_bridge.export_ai_brief(
            self.engine, findings, output_path=output_path,
            calendar=self.settings.get("calendar", "shamsi"),
        )
        self.last_brief_path = res["path"]
        return {"path": res["path"], "bytes": res["bytes"]}

    def get_brief_text(self) -> str:
        findings = self.require_findings()
        return ai_bridge.build_ai_brief(
            self.engine, findings, calendar=self.settings.get("calendar", "shamsi")
        )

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

        self._run_bg(job, action_name=f"batch:{batch_id}")

    def start_undo(self, manifest_path: str):
        def job():
            return self.orchestrator.undo_manifest(manifest_path, progress_cb=self.set_progress)

        self._run_bg(job, action_name="undo")

    def start_ffprobe(self):
        findings = self.require_findings()
        if not findings.suspected_collisions:
            raise RuntimeError("No suspected trimmed clips or camera collisions to probe.")
        if not find_ffprobe():
            raise RuntimeError("ffprobe.exe was not found. Place ffprobe.exe next to DriveRadar or add it to PATH.")

        def job():
            count = self.engine.enrich_collisions_with_ffprobe(findings)
            return {"probed": count, "collisions": findings.to_dict()["suspected_collisions"]}

        self._run_bg(job, action_name="ffprobe")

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
    def save_drive_map_file(self, serial: str, calendar: str = "shamsi") -> str:
        """Render a drive's ASCII tree map and persist it as a utf-8-sig .txt file.

        Returns the absolute path of the saved map file.
        """
        serial = (serial or "").strip().upper()
        tree_text = self.engine.render_drive_map(serial, calendar=calendar) or ""
        drive = self.catalog.get_drive(serial) or {}
        label = (drive.get("label") or drive.get("root_path") or serial).strip()
        safe_label = "".join(ch for ch in label if ch.isalnum() or ch in (" ", "-", "_")).strip() or "Drive"
        safe_label = safe_label.replace(" ", "_")
        serial_short = serial[:4] + "-" + serial[4:8] if len(serial) == 8 else serial
        maps_dir = self.maps_dir
        os.makedirs(maps_dir, exist_ok=True)
        file_name = f"Map_{safe_label}_{serial_short}.txt"
        file_path = os.path.join(maps_dir, file_name)
        with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
            f.write(tree_text)
        return file_path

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
            display_name = (fleet_row.get("display_name") if fleet_row else "") or label or serial
            total = int(conn.total_bytes) if online and conn else int((cat or {}).get("total_bytes", 0) or (fleet_row or {}).get("total_bytes", 0) or 0)
            free = int(conn.free_bytes) if online and conn else int((cat or {}).get("free_bytes", 0) or (fleet_row or {}).get("free_bytes", 0) or 0)
            used = max(0, total - free)
            used_pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
            last_scan = (cat or {}).get("last_scan_at") or (fleet_row or {}).get("last_scan_at") or ""
            file_count = int((cat or {}).get("file_count", 0) or (fleet_row or {}).get("file_count", 0) or 0)
            indexed_bytes = int((cat or {}).get("total_indexed_bytes", 0) or (fleet_row or {}).get("total_indexed_bytes", 0) or 0)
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
                "drive_type": (conn.drive_type if online and conn else (cat or {}).get("drive_type", "")),
                "filesystem": (conn.filesystem if online and conn else (cat or {}).get("filesystem", "")),
                "total_bytes": total,
                "free_bytes": free,
                "used_bytes": used,
                "used_pct": used_pct,
                "total_fmt": format_size(total),
                "free_fmt": format_size(free),
                "used_fmt": format_size(used),
                "last_scan_at": last_scan,
                "file_count": file_count,
                "total_indexed_bytes": indexed_bytes,
                "total_indexed_fmt": format_size(indexed_bytes),
                "has_tree_map": bool((cat or {}).get("tree_map")),
                "quick_hashed_count": int((cat or {}).get("quick_hashed_count", 0) or 0),
                "full_sha_count": int((cat or {}).get("full_sha_count", 0) or 0),
                "scan_errors_count": len((cat or {}).get("scan_errors", []) or []),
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
        cards.sort(key=lambda c: (0 if c.get("online") else 1, 0 if c.get("indexed") else 1, c.get("display_name", "").lower()))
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
        return out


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
                    return self._send_json({"text": ctrl.get_brief_text(), "path": ctrl.last_brief_path})
                if path == "/api/ffprobe/status":
                    return self._send_json({"available": bool(find_ffprobe())})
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
                    return self._send_json({"ok": True, "drive": res})
                if path == "/api/scan/start":
                    res = ctrl.start_scan(
                        path=data.get("path"), volume_serial=data.get("volume_serial")
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/analyze/start":
                    ctrl.start_analyze()
                    return self._send_json({"ok": True})
                if path == "/api/cancel":
                    ctrl.cancel_event.set()
                    return self._send_json({"ok": True})
                if path == "/api/ai/export-brief":
                    res = ctrl.start_export_brief(
                        output_path=data.get("path"), use_dialog=bool(data.get("use_dialog", False))
                    )
                    return self._send_json({"ok": True, **res})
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
                    if not fp or not os.path.exists(win_long_path(fp)):
                        raise RuntimeError("Path not found on this system.")
                    if os.name == "nt":
                        if os.path.isdir(fp):
                            subprocess.Popen(["explorer", os.path.normpath(fp)])
                        else:
                            subprocess.Popen(["explorer", "/select,", os.path.normpath(fp)])
                    else:
                        target = fp if os.path.isdir(fp) else os.path.dirname(fp)
                        subprocess.Popen(["xdg-open", target])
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
                    ctrl.shutdown_requested.set()
                    if ctrl.dialog_dispatcher:
                        ctrl.dialog_dispatcher.shutdown_event.set()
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
            proc = subprocess.Popen(cmd)

            def watch_browser():
                proc.wait()
                time.sleep(1.0)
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

    server = ReusableThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctrl))
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    print(f"DriveRadar v{APP_VERSION} running at {url}")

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
    launch_desktop_window(url, ctrl, dispatcher)

    try:
        dispatcher.run_main_loop()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
