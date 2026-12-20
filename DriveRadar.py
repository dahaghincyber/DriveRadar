# -*- coding: utf-8 -*-
"""
DriveRadar v2.0 - Windows Desktop App Launcher & Local API Backend
Opens as a clean native desktop window (Edge/Chrome App Mode) with true Persian RTL
and Vazirmatn typography, backed by Python's native Windows file dialogs and SHA-256 engine.

Zero external pip dependencies.
"""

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

from ui_template import HTML_UI
from vault_engine import (
    ArchiveCatalogDB,
    DuplicatePair,
    FileRecord,
    QuarantineManager,
    ScanReport,
    ScanRoot,
    ScannerEngine,
    export_report_csv,
    find_ffprobe,
    format_duration,
    format_size,
    probe_media_duration,
    win_long_path,
)


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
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
        import tkinter as tk
        from tkinter import filedialog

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
                            res = filedialog.askdirectory(parent=root, title=kw.get("title", "انتخاب پوشه"))
                        elif kind == "open_json":
                            res = filedialog.askopenfilename(
                                parent=root,
                                title=kw.get("title", "انتخاب فایل مانیفست"),
                                filetypes=[("JSON Manifest", "*.json")],
                            )
                        elif kind == "save_csv":
                            res = filedialog.asksaveasfilename(
                                parent=root,
                                title=kw.get("title", "ذخیره گزارش اکسل"),
                                defaultextension=".csv",
                                filetypes=[("CSV File", "*.csv")],
                                initialfile=kw.get("initialfile", "DriveRadar_Report.csv"),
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
        self.dialog_dispatcher = dialog_dispatcher
        self.quarantine_mgr = QuarantineManager(os.path.join(self.app_dir, "manifests"))
        self.catalog_db = ArchiveCatalogDB(os.path.join(self.app_dir, "driveradar_catalog.db"))

        self.lock = threading.Lock()
        self.cancel_event = threading.Event()
        self.busy = False
        self.stage = ""
        self.percent = 0.0
        self.detail = ""
        self.last_error = ""
        self.last_result: Any = None

        self.current_report: Optional[ScanReport] = None
        self.offline_matches: List[Dict] = []
        self.last_ping = time.time()
        self.shutdown_requested = threading.Event()

    def set_progress(self, stage: str, percent: float, detail: str = ""):
        with self.lock:
            self.stage = stage
            self.percent = max(0.0, min(100.0, float(percent)))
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
            }

    def _run_bg(self, fn):
        with self.lock:
            if self.busy:
                raise RuntimeError("یک عملیات دیگر در حال اجراست.")
            self.busy = True
            self.last_error = ""
            self.last_result = None
            self.percent = 0.0
            self.stage = "در حال آماده‌سازی..."
            self.detail = ""
            self.cancel_event.clear()

        def wrapper():
            try:
                res = fn()
                with self.lock:
                    self.last_result = res
            except Exception as e:
                with self.lock:
                    self.last_error = str(e)
            finally:
                with self.lock:
                    self.busy = False

        threading.Thread(target=wrapper, daemon=True).start()

    def start_scan(self, roots_data: List[Dict], protect_enabled: bool, min_mb: float):
        roots = [ScanRoot(path=r["path"], role=r["role"]) for r in roots_data]
        min_bytes = max(0, int(float(min_mb) * 1024 * 1024))

        def job():
            engine = ScannerEngine(protect_enabled=protect_enabled, min_size_bytes=min_bytes)
            report = engine.scan(roots, cancel_event=self.cancel_event, progress_cb=self.set_progress)
            self.current_report = report
            return {"ok": True}

        self._run_bg(job)

    def serialize_report(self) -> Dict:
        r = self.current_report
        if not r:
            return {
                "total_files_scanned": 0,
                "total_bytes_fmt": "0 B",
                "reclaimable_fmt": "0 B",
                "has_both_roles": False,
                "elapsed_sec": 0,
                "protected_count": 0,
                "exact_duplicates": [],
                "unique_in_cleanup": [],
                "suspected_trims": [],
                "errors": [],
            }
        reclaim = sum(p.size for p in r.exact_duplicates)
        return {
            "total_files_scanned": r.total_files_scanned,
            "total_bytes_fmt": format_size(r.total_bytes_scanned),
            "reclaimable_fmt": format_size(reclaim),
            "has_both_roles": r.has_both_roles,
            "elapsed_sec": round(r.elapsed_sec, 1),
            "protected_count": len(r.protected_duplicates_skipped),
            "exact_duplicates": [
                {
                    "idx": i,
                    "name": p.duplicate.name,
                    "size": p.size,
                    "size_fmt": format_size(p.size),
                    "master_path": p.master.path,
                    "dup_path": p.duplicate.path,
                    "reason": p.reason,
                    "sha_short": p.sha256[:10],
                    "selected": p.selected,
                }
                for i, p in enumerate(r.exact_duplicates)
            ],
            "unique_in_cleanup": [
                {
                    "name": rec.name,
                    "ext": rec.ext,
                    "size": rec.size,
                    "size_fmt": format_size(rec.size),
                    "path": rec.path,
                }
                for rec in r.unique_in_cleanup
            ],
            "suspected_trims": [
                {
                    "filename": t.filename,
                    "size_ratio_pct": t.size_ratio_pct,
                    "diagnosis": t.diagnosis,
                    "larger_path": t.larger_file.path,
                    "larger_size_fmt": format_size(t.larger_file.size),
                    "larger_dur": format_duration(t.larger_duration),
                    "smaller_path": t.smaller_file.path,
                    "smaller_size_fmt": format_size(t.smaller_file.size),
                    "smaller_dur": format_duration(t.smaller_duration),
                }
                for t in r.suspected_trims
            ],
            "errors": r.errors[:20],
        }

    def start_quarantine(self):
        if not self.current_report:
            raise RuntimeError("ابتدا یک بررسی انجام دهید.")
        active = [p for p in self.current_report.exact_duplicates if p.selected]
        if not active:
            raise RuntimeError("هیچ فایلی برای انتقال به قرنطینه انتخاب نشده است.")

        def job():
            res = self.quarantine_mgr.execute_quarantine(active, reverify_master=True, progress_cb=self.set_progress)
            moved_paths = set()
            if os.path.exists(res["manifest_path"]):
                with open(res["manifest_path"], "r", encoding="utf-8") as f:
                    m = json.load(f)
                moved_paths = {os.path.normcase(e["original_path"]) for e in m.get("entries", [])}
            self.current_report.exact_duplicates = [
                p for p in self.current_report.exact_duplicates
                if os.path.normcase(p.duplicate.path) not in moved_paths
            ]
            return res

        self._run_bg(job)

    def start_rescue_unique(self, dest_dir: str):
        if not self.current_report or not self.current_report.unique_in_cleanup:
            raise RuntimeError("فایل یکتایی برای کپی وجود ندارد.")
        targets = list(self.current_report.unique_in_cleanup)

        def job():
            copied = 0
            errors = []
            total = len(targets)
            for idx, rec in enumerate(targets, start=1):
                if self.cancel_event.is_set():
                    break
                self.set_progress(f"کپی فایل‌های یکتا ({idx:,} از {total:,})", (idx / total) * 100.0, rec.name)
                rel = os.path.relpath(rec.path, rec.root_path)
                dst = os.path.join(dest_dir, os.path.basename(rec.root_path), rel)
                try:
                    os.makedirs(win_long_path(os.path.dirname(dst)), exist_ok=True)
                    shutil.copy2(win_long_path(rec.path), win_long_path(dst))
                    copied += 1
                except Exception as e:
                    errors.append(str(e))
            return {"copied": copied, "errors": errors}

        self._run_bg(job)

    def start_ffprobe_trims(self):
        if not self.current_report or not self.current_report.suspected_trims:
            raise RuntimeError("فایل همنام مشکوکی برای بررسی زمان وجود ندارد.")
        if not find_ffprobe():
            raise RuntimeError("فایل ffprobe.exe پیدا نشد. برای خواندن مدت‌زمان ویدیوها، ffprobe.exe را کنار برنامه قرار دهید.")
        trims = self.current_report.suspected_trims

        def job():
            total = len(trims)
            for idx, t in enumerate(trims, start=1):
                if self.cancel_event.is_set():
                    break
                self.set_progress(f"استخراج مدت‌زمان ({idx:,} از {total:,})", (idx / total) * 100.0, t.filename)
                t.larger_duration = probe_media_duration(t.larger_file.path)
                t.smaller_duration = probe_media_duration(t.smaller_file.path)
            return {"ok": True}

        self._run_bg(job)

    def start_catalog_index(self, label: str, path: str, full_sha: bool):
        def job():
            return self.catalog_db.index_drive(
                label, path, compute_full=full_sha, cancel_event=self.cancel_event, progress_cb=self.set_progress
            )
        self._run_bg(job)

    def start_catalog_compare(self, path: str):
        def job():
            res = self.catalog_db.compare_folder_against_catalog(
                path, cancel_event=self.cancel_event, progress_cb=self.set_progress
            )
            self.offline_matches = res.get("matches", [])
            unmatched = res.get("unmatched", [])
            return {
                "cancelled": res.get("cancelled", False),
                "matched_size_fmt": format_size(sum(m["file"].size for m in self.offline_matches)),
                "unmatched_count": len(unmatched),
                "unmatched_size_fmt": format_size(sum(r.size for r in unmatched)),
                "matches": [
                    {
                        "name": m["file"].name,
                        "size_fmt": format_size(m["file"].size),
                        "local_path": m["file"].path,
                        "matched_drive": m["matched_drive"],
                        "matched_path": m["matched_path"],
                        "verification": m["verification"],
                    }
                    for m in self.offline_matches
                ],
            }
        self._run_bg(job)

    def start_catalog_quarantine(self):
        if not self.offline_matches:
            raise RuntimeError("ابتدا مقایسه آفلاین را اجرا کنید.")
        safe_pairs = []
        for idx, m in enumerate(self.offline_matches, start=1):
            rec = m["file"]
            if rec.is_protected or not m.get("sha256"):
                continue
            remote_stub = FileRecord(
                path=f"[{m['matched_drive']}] {m['matched_path']}",
                name=rec.name, ext=rec.ext, size=rec.size, mtime=rec.mtime,
                root_path=m["matched_drive"], role="MASTER", full_hash=m["sha256"],
            )
            safe_pairs.append(
                DuplicatePair(
                    group_id=idx, sha256=m["sha256"], size=rec.size,
                    master=remote_stub, duplicate=rec, selected=True,
                    reason=f"تطبیق SHA-256 با هارد آفلاین {m['matched_drive']}",
                )
            )
        if not safe_pairs:
            raise RuntimeError("هیچ فایل غیرمحافظت‌شده با تایید SHA-256 کامل برای قرنطینه وجود ندارد.")

        def job():
            return self.quarantine_mgr.execute_quarantine(safe_pairs, reverify_master=False, progress_cb=self.set_progress)
        self._run_bg(job)

    def start_undo(self, manifest_path: str):
        def job():
            return self.quarantine_mgr.undo_quarantine(manifest_path, progress_cb=self.set_progress)
        self._run_bg(job)


def make_handler(ctrl: AppController):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, obj: Any, code: int = 200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> Dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/" or path == "/index.html":
                body = HTML_UI.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path.startswith("/fonts/"):
                fname = os.path.basename(path)
                fpath = os.path.join(ctrl.app_dir, "fonts", fname)
                if os.path.isfile(fpath):
                    with open(fpath, "rb") as f:
                        data = f.read()
                    ctype = "font/woff2" if fname.endswith(".woff2") else "font/ttf"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_error(404)
                return

            if path == "/api/ping":
                ctrl.last_ping = time.time()
                self._send_json({"ok": True})
            elif path == "/api/status":
                self._send_json(ctrl.get_status())
            elif path == "/api/report":
                self._send_json(ctrl.serialize_report())
            elif path == "/api/catalog/drives":
                self._send_json(ctrl.catalog_db.list_drives())
            elif path == "/api/undo/list":
                self._send_json(ctrl.quarantine_mgr.list_manifests())
            else:
                self.send_error(404)

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                data = self._read_json()
                if path == "/api/browse-folder":
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("دیالوگ گرافیکی در دسترس نیست.")
                    p = ctrl.dialog_dispatcher.request_dialog("folder", title=data.get("title", "انتخاب پوشه"))
                    self._send_json({"path": p})
                elif path == "/api/browse-manifest":
                    if not ctrl.dialog_dispatcher:
                        raise RuntimeError("دیالوگ گرافیکی در دسترس نیست.")
                    p = ctrl.dialog_dispatcher.request_dialog("open_json", title="انتخاب فایل undo_manifest.json")
                    self._send_json({"path": p})
                elif path == "/api/scan/start":
                    ctrl.start_scan(data.get("roots", []), bool(data.get("protect_enabled", True)), float(data.get("min_mb", 1)))
                    self._send_json({"ok": True})
                elif path == "/api/cancel":
                    ctrl.cancel_event.set()
                    self._send_json({"ok": True})
                elif path == "/api/pair/select":
                    idx = int(data["idx"])
                    if ctrl.current_report and 0 <= idx < len(ctrl.current_report.exact_duplicates):
                        ctrl.current_report.exact_duplicates[idx].selected = bool(data["selected"])
                    self._send_json({"ok": True})
                elif path == "/api/pair/select-all":
                    if ctrl.current_report:
                        val = bool(data["selected"])
                        for p in ctrl.current_report.exact_duplicates:
                            p.selected = val
                    self._send_json({"ok": True})
                elif path == "/api/pair/swap":
                    idx = int(data["idx"])
                    if ctrl.current_report and 0 <= idx < len(ctrl.current_report.exact_duplicates):
                        pair = ctrl.current_report.exact_duplicates[idx]
                        pair.master, pair.duplicate = pair.duplicate, pair.master
                        pair.reason = "جابه‌جایی دستی توسط کاربر"
                    self._send_json({"ok": True})
                elif path == "/api/open-explorer":
                    fp = data.get("path", "")
                    if not fp or not os.path.exists(win_long_path(fp)):
                        raise RuntimeError("مسیر مورد نظر روی سیستم یافت نشد.")
                    if os.name == "nt":
                        subprocess.Popen(["explorer", "/select,", os.path.normpath(fp)])
                    else:
                        subprocess.Popen(["xdg-open", os.path.dirname(fp)])
                    self._send_json({"ok": True})
                elif path == "/api/quarantine/run":
                    ctrl.start_quarantine()
                    self._send_json({"ok": True})
                elif path == "/api/rescue-unique":
                    ctrl.start_rescue_unique(data["dest_dir"])
                    self._send_json({"ok": True})
                elif path == "/api/export-csv":
                    if not ctrl.current_report:
                        raise RuntimeError("گزارشی موجود نیست.")
                    out_path = data.get("path")
                    if not out_path and ctrl.dialog_dispatcher:
                        out_path = ctrl.dialog_dispatcher.request_dialog("save_csv", title="ذخیره گزارش اکسل (CSV)")
                    if out_path:
                        export_report_csv(ctrl.current_report, out_path)
                    self._send_json({"path": out_path})
                elif path == "/api/ffprobe-trims":
                    ctrl.start_ffprobe_trims()
                    self._send_json({"ok": True})
                elif path == "/api/catalog/index":
                    ctrl.start_catalog_index(data["label"], data["path"], bool(data.get("full_sha", True)))
                    self._send_json({"ok": True})
                elif path == "/api/catalog/delete":
                    ctrl.catalog_db.delete_drive(data["label"])
                    self._send_json({"ok": True})
                elif path == "/api/catalog/compare":
                    ctrl.start_catalog_compare(data["path"])
                    self._send_json({"ok": True})
                elif path == "/api/catalog/quarantine":
                    ctrl.start_catalog_quarantine()
                    self._send_json({"ok": True})
                elif path == "/api/undo/run":
                    ctrl.start_undo(data["path"])
                    self._send_json({"ok": True})
                elif path == "/api/shutdown":
                    ctrl.shutdown_requested.set()
                    if ctrl.dialog_dispatcher:
                        ctrl.dialog_dispatcher.shutdown_event.set()
                    self._send_json({"ok": True})
                else:
                    self.send_error(404)
            except Exception as e:
                self._send_json({"error": str(e)}, code=400)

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
        profile_dir = os.path.join(tempfile.gettempdir(), "DriveRadar_AppProfile_v2")
        os.makedirs(profile_dir, exist_ok=True)
        cmd = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1260,820",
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

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    def heartbeat_watchdog():
        time.sleep(15)
        while not ctrl.shutdown_requested.is_set():
            time.sleep(5)
            if not ctrl.busy and (time.time() - ctrl.last_ping) > 25.0:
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
