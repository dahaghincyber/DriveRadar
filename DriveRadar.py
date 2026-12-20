# -*- coding: utf-8 -*-
"""
DriveRadar v1.0 - Windows Archival Deduplication & Media Safety Suite
Built for high-volume Cinema / Documentary Post-Production Archives.

Zero external pip dependencies (uses Python standard library: tkinter, sqlite3, hashlib).
"""

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import List, Optional

from vault_engine import (
    ArchiveCatalogDB,
    DuplicatePair,
    FileRecord,
    QuarantineManager,
    ScanReport,
    ScanRoot,
    ScannerEngine,
    SuspectedTrimPair,
    export_report_csv,
    format_duration,
    format_size,
    probe_media_duration,
    win_long_path,
)

# High-contrast Brutalist Dark Studio Palette
BG_MAIN = "#101012"
BG_PANEL = "#18181C"
BG_INPUT = "#222228"
BG_HOVER = "#2A2A32"
BORDER = "#32323C"
FG_PRIMARY = "#F4F4F6"
FG_MUTED = "#A0A0B0"
ACCENT_YELLOW = "#FFE200"
ACCENT_TEAL = "#00E5C0"
ACCENT_RED = "#FF4D4D"
ACCENT_ORANGE = "#FF9F1C"

FONT_FAMILY = "Tahoma" if os.name == "nt" else "DejaVu Sans"


def open_in_explorer(filepath: str):
    if not filepath or not os.path.exists(win_long_path(filepath)):
        messagebox.showwarning("فایل یافت نشد", f"مسیر زیر روی سیستم موجود نیست:\n{filepath}")
        return
    if os.name == "nt":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(filepath)])
    else:
        folder = os.path.dirname(filepath)
        subprocess.Popen(["xdg-open", folder])


class DriveRadarApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("DriveRadar v1.0 — سامانه ایمن تطبیق و مرتب‌سازی آرشیو رسانه‌ای")
        self.root.geometry("1280x820")
        self.root.minsize(1050, 700)
        self.root.configure(bg=BG_MAIN)

        self.scan_roots: List[ScanRoot] = []
        self.current_report: Optional[ScanReport] = None
        self.cancel_event = threading.Event()
        self.is_busy = False
        self.quarantine_mgr = QuarantineManager()
        self.catalog_db = ArchiveCatalogDB()
        self.offline_matches = []

        self._setup_styles()
        self._build_header()
        self._build_tabs()
        self._build_status_bar()
        self._refresh_catalog_drives()

    def _setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(".", background=BG_MAIN, foreground=FG_PRIMARY, font=(FONT_FAMILY, 9))
        style.configure("TFrame", background=BG_MAIN)
        style.configure("Panel.TFrame", background=BG_PANEL)
        style.configure("TLabel", background=BG_MAIN, foreground=FG_PRIMARY, font=(FONT_FAMILY, 9))
        style.configure("Panel.TLabel", background=BG_PANEL, foreground=FG_PRIMARY, font=(FONT_FAMILY, 9))
        style.configure("Muted.TLabel", background=BG_PANEL, foreground=FG_MUTED, font=(FONT_FAMILY, 8))
        style.configure("Title.TLabel", background=BG_MAIN, foreground=ACCENT_YELLOW, font=(FONT_FAMILY, 13, "bold"))
        style.configure("Stat.TLabel", background=BG_PANEL, foreground=ACCENT_TEAL, font=(FONT_FAMILY, 10, "bold"))

        # Notebook tabs
        style.configure("TNotebook", background=BG_MAIN, borderwidth=0, tabmargins=[2, 5, 2, 0])
        style.configure(
            "TNotebook.Tab",
            background=BG_PANEL,
            foreground=FG_MUTED,
            padding=[14, 8],
            font=(FONT_FAMILY, 9, "bold"),
            borderwidth=1,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_INPUT)],
            foreground=[("selected", ACCENT_YELLOW)],
        )

        # Treeview
        style.configure(
            "Treeview",
            background=BG_INPUT,
            foreground=FG_PRIMARY,
            fieldbackground=BG_INPUT,
            rowheight=26,
            borderwidth=0,
            font=(FONT_FAMILY, 9),
        )
        style.configure(
            "Treeview.Heading",
            background=BG_PANEL,
            foreground=ACCENT_YELLOW,
            relief="flat",
            font=(FONT_FAMILY, 9, "bold"),
            padding=[6, 6],
        )
        style.map("Treeview", background=[("selected", "#343444")], foreground=[("selected", "#FFFFFF")])

        # Progressbar
        style.configure(
            "Yellow.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT_YELLOW,
            bordercolor=BORDER,
            lightcolor=ACCENT_YELLOW,
            darkcolor=ACCENT_YELLOW,
        )

        # Checkbuttons
        style.configure(
            "Dark.TCheckbutton",
            background=BG_PANEL,
            foreground=FG_PRIMARY,
            font=(FONT_FAMILY, 9),
        )
        style.map("Dark.TCheckbutton", background=[("active", BG_PANEL)])

    def _btn(self, parent, text, command, bg=BG_INPUT, fg=FG_PRIMARY, bold=False, width=None):
        fnt = (FONT_FAMILY, 9, "bold") if bold else (FONT_FAMILY, 9)
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=BG_HOVER,
            activeforeground=fg,
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=fnt,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        if width:
            btn.configure(width=width)
        return btn

    def _build_header(self):
        hdr = tk.Frame(self.root, bg=BG_MAIN, padx=14, pady=10)
        hdr.pack(fill="x")

        tk.Label(
            hdr,
            text="DRIVERADAR  //  نسخه 1.0",
            bg=BG_MAIN,
            fg=ACCENT_YELLOW,
            font=(FONT_FAMILY, 13, "bold"),
        ).pack(side="right")

        tk.Label(
            hdr,
            text="قانون ایمنی مطلق: هیچ فایلی مستقیماً حذف (Delete) نمی‌شود — فقط انتقال به قرنطینه با قابلیت بازگردانی ۱-کلیک + تایید SHA-256",
            bg=BG_MAIN,
            fg=ACCENT_TEAL,
            font=(FONT_FAMILY, 9),
        ).pack(side="left")

        tk.Frame(self.root, bg=ACCENT_YELLOW, height=2).pack(fill="x")

    def _build_tabs(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(8, 4))

        self.tab_live = ttk.Frame(self.notebook)
        self.tab_unique = ttk.Frame(self.notebook)
        self.tab_trims = ttk.Frame(self.notebook)
        self.tab_catalog = ttk.Frame(self.notebook)
        self.tab_undo = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_live, text=" ۱. اسکن و قرنطینه تکراری‌ها ")
        self.notebook.add(self.tab_unique, text=" ۲. فایل‌های یکتای پوشه هدف (نجات موسیقی) ")
        self.notebook.add(self.tab_trims, text=" ۳. همنام‌های غیرهمسان (تریم پریمیر / دوربین) ")
        self.notebook.add(self.tab_catalog, text=" ۴. بانک آفلاین هاردها (۱۴ درایو) ")
        self.notebook.add(self.tab_undo, text=" ۵. بازگردانی قرنطینه (Undo) ")

        self._build_tab_live()
        self._build_tab_unique()
        self._build_tab_trims()
        self._build_tab_catalog()
        self._build_tab_undo()

    def _build_status_bar(self):
        bar = tk.Frame(self.root, bg=BG_PANEL, padx=12, pady=8, highlightthickness=1, highlightbackground=BORDER)
        bar.pack(fill="x", side="bottom")

        self.lbl_status = tk.Label(bar, text="آماده برای شروع. مسیرهای مرجع (Master) و هدف (Cleanup) را اضافه کنید.", bg=BG_PANEL, fg=FG_PRIMARY, font=(FONT_FAMILY, 9))
        self.lbl_status.pack(side="right")

        self.progress = ttk.Progressbar(bar, style="Yellow.Horizontal.TProgressbar", length=320, mode="determinate")
        self.progress.pack(side="left", padx=(0, 10))

        self.btn_stop = self._btn(bar, "توقف عملیات", self._cancel_operation, bg="#3A1A1A", fg=ACCENT_RED, bold=True)
        self.btn_stop.pack(side="left", padx=(0, 10))
        self.btn_stop.configure(state="disabled")

    def _set_status(self, msg: str, pct: Optional[float] = None):
        def _upd():
            self.lbl_status.configure(text=msg)
            if pct is not None:
                self.progress["value"] = max(0.0, min(100.0, pct))
        self.root.after(0, _upd)

    def _set_busy(self, busy: bool):
        def _upd():
            self.is_busy = busy
            self.btn_stop.configure(state="normal" if busy else "disabled")
            self.btn_start_scan.configure(state="disabled" if busy else "normal")
        self.root.after(0, _upd)

    def _cancel_operation(self):
        self.cancel_event.set()
        self._set_status("در حال متوقف کردن عملیات به شکل ایمن...")

    # =========================================================================
    # TAB 1: LIVE SCAN & QUARANTINE
    # =========================================================================
    def _build_tab_live(self):
        top = tk.Frame(self.tab_live, bg=BG_PANEL, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER)
        top.pack(fill="x", pady=(6, 6))

        # Left side: Controls to add folders
        ctrl = tk.Frame(top, bg=BG_PANEL)
        ctrl.pack(fill="x", pady=(0, 6))

        self._btn(ctrl, "+ افزودن پوشه/هارد مرجع (Master - نگه دار)", lambda: self._add_root("MASTER"), bg="#12302A", fg=ACCENT_TEAL, bold=True).pack(side="right", padx=4)
        self._btn(ctrl, "+ افزودن پوشه/هارد هدف پاک‌سازی (Cleanup / Collect)", lambda: self._add_root("CLEANUP"), bg="#332A10", fg=ACCENT_YELLOW, bold=True).pack(side="right", padx=4)
        self._btn(ctrl, "حذف مسیر انتخاب‌شده", self._remove_selected_root).pack(side="right", padx=4)
        self._btn(ctrl, "پاک کردن لیست", self._clear_roots).pack(side="right", padx=4)

        self.btn_start_scan = self._btn(ctrl, "▶ شروع اسکن ۳-مرحله‌ای (SHA-256)", self._start_live_scan, bg=ACCENT_YELLOW, fg="#000000", bold=True)
        self.btn_start_scan.pack(side="left", padx=4)

        # Roots list + options
        mid_top = tk.Frame(top, bg=BG_PANEL)
        mid_top.pack(fill="x")

        cols_r = ("role", "path")
        self.tree_roots = ttk.Treeview(mid_top, columns=cols_r, show="headings", height=4)
        self.tree_roots.heading("role", text="نقش در تطبیق")
        self.tree_roots.heading("path", text="مسیر پوشه یا درایو")
        self.tree_roots.column("role", width=210, anchor="center")
        self.tree_roots.column("path", width=650, anchor="w")
        self.tree_roots.pack(side="right", fill="x", expand=True)

        opts = tk.Frame(mid_top, bg=BG_PANEL, padx=12)
        opts.pack(side="left", fill="y")

        self.var_protect_exts = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            opts,
            text="محافظت خودکار از فایل‌های پروژه و سند (.prproj, .aep, .psd, .srt, ...)",
            variable=self.var_protect_exts,
            style="Dark.TCheckbutton",
        ).pack(anchor="e", pady=2)

        size_row = tk.Frame(opts, bg=BG_PANEL)
        size_row.pack(anchor="e", pady=4)
        self.var_min_mb = tk.StringVar(value="1")
        tk.Entry(size_row, textvariable=self.var_min_mb, width=6, bg=BG_INPUT, fg=ACCENT_YELLOW, insertbackground=FG_PRIMARY, relief="flat", justify="center").pack(side="left", padx=4)
        tk.Label(size_row, text="حداقل حجم فایل برای بررسی (مگابایت — 0 یعنی همه فایل‌ها):", bg=BG_PANEL, fg=FG_MUTED, font=(FONT_FAMILY, 8)).pack(side="right")

        # Stats summary ribbon
        stats_bar = tk.Frame(self.tab_live, bg=BG_PANEL, padx=10, pady=6, highlightthickness=1, highlightbackground=BORDER)
        stats_bar.pack(fill="x", pady=(0, 6))
        self.lbl_stats = tk.Label(
            stats_bar,
            text="تعداد کل اسکن‌شده: 0  |  تکراری‌های قطعی (SHA-256): 0  |  فضای قابل آزادسازی: 0 GB  |  فایل‌های یکتا در هدف: 0  |  همنام غیرهمسان (تریم/دوربین): 0",
            bg=BG_PANEL,
            fg=ACCENT_TEAL,
            font=(FONT_FAMILY, 9, "bold"),
        )
        self.lbl_stats.pack(side="right")

        # Results Treeview
        res_frame = tk.Frame(self.tab_live, bg=BG_MAIN)
        res_frame.pack(fill="both", expand=True)

        cols_d = ("sel", "name", "size", "master", "dup", "reason", "sha")
        self.tree_dups = ttk.Treeview(res_frame, columns=cols_d, show="headings")
        self.tree_dups.heading("sel", text="انتخاب")
        self.tree_dups.heading("name", text="نام فایل")
        self.tree_dups.heading("size", text="حجم")
        self.tree_dups.heading("master", text="نسخه مرجع (حفظ می‌شود)")
        self.tree_dups.heading("dup", text="نسخه تکراری (انتقال به قرنطینه)")
        self.tree_dups.heading("reason", text="علت انتخاب مرجع")
        self.tree_dups.heading("sha", text="SHA-256")

        self.tree_dups.column("sel", width=55, anchor="center")
        self.tree_dups.column("name", width=180, anchor="w")
        self.tree_dups.column("size", width=85, anchor="center")
        self.tree_dups.column("master", width=330, anchor="w")
        self.tree_dups.column("dup", width=330, anchor="w")
        self.tree_dups.column("reason", width=180, anchor="e")
        self.tree_dups.column("sha", width=95, anchor="center")

        sb_y = ttk.Scrollbar(res_frame, orient="vertical", command=self.tree_dups.yview)
        sb_x = ttk.Scrollbar(res_frame, orient="horizontal", command=self.tree_dups.xview)
        self.tree_dups.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.tree_dups.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        res_frame.grid_rowconfigure(0, weight=1)
        res_frame.grid_columnconfigure(0, weight=1)

        self.tree_dups.bind("<Double-1>", self._toggle_dup_selection)

        # Action Footer for Tab 1
        act = tk.Frame(self.tab_live, bg=BG_PANEL, padx=10, pady=8, highlightthickness=1, highlightbackground=BORDER)
        act.pack(fill="x", pady=(6, 0))

        self._btn(act, "تغییر وضعیت تیک ردیف (یا دابل‌کلیک)", self._toggle_dup_selection).pack(side="right", padx=3)
        self._btn(act, "انتخاب همه", lambda: self._set_all_dups(True)).pack(side="right", padx=3)
        self._btn(act, "لغو انتخاب همه", lambda: self._set_all_dups(False)).pack(side="right", padx=3)
        self._btn(act, "⇄ جابه‌جایی مرجع و تکراری (Swap)", self._swap_selected_master_dup, bg="#252535", fg=ACCENT_ORANGE).pack(side="right", padx=3)
        self._btn(act, "باز کردن مسیر مرجع", lambda: self._open_dup_folder(is_master=True)).pack(side="right", padx=3)
        self._btn(act, "باز کردن مسیر تکراری", lambda: self._open_dup_folder(is_master=False)).pack(side="right", padx=3)

        self._btn(act, "انتقال موارد انتخاب‌شده به قرنطینه ایمن", self._execute_quarantine_ui, bg="#402020", fg=ACCENT_RED, bold=True).pack(side="left", padx=4)
        self._btn(act, "خروجی اکسل (CSV)", self._export_csv_ui, bg="#183028", fg=ACCENT_TEAL, bold=True).pack(side="left", padx=4)

    def _add_root(self, role: str):
        folder = filedialog.askdirectory(title="انتخاب پوشه یا درایو")
        if not folder:
            return
        folder = os.path.abspath(folder)
        for existing in self.scan_roots:
            if os.path.normcase(existing.path) == os.path.normcase(folder):
                messagebox.showinfo("تکراری", "این مسیر قبلاً به لیست اضافه شده است.")
                return
        self.scan_roots.append(ScanRoot(path=folder, role=role))
        self._refresh_roots_tree()

    def _remove_selected_root(self):
        sel = self.tree_roots.selection()
        if not sel:
            return
        idx = self.tree_roots.index(sel[0])
        if 0 <= idx < len(self.scan_roots):
            self.scan_roots.pop(idx)
        self._refresh_roots_tree()

    def _clear_roots(self):
        self.scan_roots.clear()
        self._refresh_roots_tree()

    def _refresh_roots_tree(self):
        for item in self.tree_roots.get_children():
            self.tree_roots.delete(item)
        for r in self.scan_roots:
            role_txt = "مرجع (Master - حفظ می‌شود)" if r.role == "MASTER" else "هدف پاک‌سازی (Cleanup / Collect)"
            self.tree_roots.insert("", "end", values=(role_txt, r.path))

    def _start_live_scan(self):
        if self.is_busy:
            return
        if not self.scan_roots:
            messagebox.showwarning("مسیر خالی", "لطفاً حداقل یک پوشه یا درایو اضافه کنید.")
            return
        try:
            min_mb = float(self.var_min_mb.get().strip() or "0")
            min_bytes = max(0, int(min_mb * 1024 * 1024))
        except ValueError:
            messagebox.showerror("خطای ورودی", "حداقل حجم فایل باید عدد باشد.")
            return

        self.cancel_event.clear()
        self._set_busy(True)
        roots_copy = list(self.scan_roots)
        protect = self.var_protect_exts.get()

        def worker():
            engine = ScannerEngine(protect_enabled=protect, min_size_bytes=min_bytes)
            report = engine.scan(roots_copy, cancel_event=self.cancel_event, progress_cb=self._set_status)
            self.current_report = report
            self.root.after(0, lambda: self._populate_report_ui(report))
            self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _populate_report_ui(self, report: ScanReport):
        # Clear trees
        for tv in (self.tree_dups, self.tree_unique, self.tree_trims):
            for item in tv.get_children():
                tv.delete(item)

        reclaimable = sum(p.size for p in report.exact_duplicates)
        self.lbl_stats.configure(
            text=(
                f"کل اسکن‌شده: {report.total_files_scanned:,} فایل ({format_size(report.total_bytes_scanned)})  |  "
                f"تکراری قطعی SHA-256: {len(report.exact_duplicates):,} ({format_size(reclaimable)})  |  "
                f"یکتا در هدف (محفوظ): {len(report.unique_in_cleanup):,}  |  "
                f"همنام غیرهمسان: {len(report.suspected_trims):,}  |  "
                f"پروژه محافظت‌شده: {len(report.protected_duplicates_skipped):,}  |  "
                f"زمان: {report.elapsed_sec:.1f}s"
            )
        )

        # Tab 1: Exact Duplicates
        for i, p in enumerate(report.exact_duplicates):
            chk = "☑" if p.selected else "☐"
            self.tree_dups.insert(
                "", "end", iid=str(i),
                values=(chk, p.duplicate.name, format_size(p.size), p.master.path, p.duplicate.path, p.reason, p.sha256[:12])
            )

        # Tab 2: Unique in Cleanup
        for i, r in enumerate(report.unique_in_cleanup):
            self.tree_unique.insert(
                "", "end", iid=str(i),
                values=(r.name, r.ext or "—", format_size(r.size), r.path)
            )

        # Tab 3: Suspected Trims / Camera Name Collisions
        for i, t in enumerate(report.suspected_trims):
            self.tree_trims.insert(
                "", "end", iid=str(i),
                values=(
                    t.filename,
                    format_size(t.larger_file.size),
                    format_duration(t.larger_duration),
                    format_size(t.smaller_file.size),
                    format_duration(t.smaller_duration),
                    f"{t.size_ratio_pct}%",
                    t.diagnosis,
                    t.larger_file.path,
                    t.smaller_file.path,
                )
            )

        if report.errors:
            messagebox.showwarning(
                "گزارش خطاهای خواندن",
                f"اسکن انجام شد اما در خواندن {len(report.errors)} فایل خطا رخ داد (احتمالاً فایل در حال استفاده یا محدودیت دسترسی).\nنمونه:\n" + "\n".join(report.errors[:5]),
            )

    def _toggle_dup_selection(self, event=None):
        if not self.current_report:
            return
        for iid in self.tree_dups.selection():
            idx = int(iid)
            pair = self.current_report.exact_duplicates[idx]
            pair.selected = not pair.selected
            vals = list(self.tree_dups.item(iid, "values"))
            vals[0] = "☑" if pair.selected else "☐"
            self.tree_dups.item(iid, values=vals)

    def _set_all_dups(self, state: bool):
        if not self.current_report:
            return
        for i, pair in enumerate(self.current_report.exact_duplicates):
            pair.selected = state
            iid = str(i)
            if self.tree_dups.exists(iid):
                vals = list(self.tree_dups.item(iid, "values"))
                vals[0] = "☑" if state else "☐"
                self.tree_dups.item(iid, values=vals)

    def _swap_selected_master_dup(self):
        if not self.current_report:
            return
        for iid in self.tree_dups.selection():
            idx = int(iid)
            pair = self.current_report.exact_duplicates[idx]
            pair.master, pair.duplicate = pair.duplicate, pair.master
            pair.reason = "جابه‌جایی دستی توسط کاربر (Swap)"
            vals = (
                "☑" if pair.selected else "☐",
                pair.duplicate.name,
                format_size(pair.size),
                pair.master.path,
                pair.duplicate.path,
                pair.reason,
                pair.sha256[:12],
            )
            self.tree_dups.item(iid, values=vals)

    def _open_dup_folder(self, is_master: bool):
        if not self.current_report:
            return
        sel = self.tree_dups.selection()
        if not sel:
            return
        pair = self.current_report.exact_duplicates[int(sel[0])]
        open_in_explorer(pair.master.path if is_master else pair.duplicate.path)

    def _execute_quarantine_ui(self):
        if self.is_busy or not self.current_report:
            return
        active = [p for p in self.current_report.exact_duplicates if p.selected]
        if not active:
            messagebox.showinfo("هیچ موردی انتخاب نشده", "هیچ فایل تکراری برای انتقال به قرنطینه تیک نخورده است.")
            return
        total_sz = sum(p.size for p in active)
        confirm = messagebox.askyesno(
            "تایید انتقال به قرنطینه ایمن",
            f"تعداد {len(active):,} فایل تکراری تاییدشده با SHA-256 (مجموع حجم: {format_size(total_sz)}) به پوشه قرنطینه (_DRIVERADAR_QUARANTINE_) در همان درایو منتقل خواهند شد.\n\n"
            "• هیچ فایلی حذف دائم (Delete) نمی‌شود.\n"
            "• قبل از انتقال هر فایل، وجود و سلامت نسخه مرجع مجدداً بررسی می‌شود.\n"
            "• فایل بازگردانی ۱-کلیک (Undo Manifest) به‌طور خودکار ساخته می‌شود.\n\n"
            "آیا مایل به ادامه هستید؟",
        )
        if not confirm:
            return

        self._set_busy(True)

        def worker():
            res = self.quarantine_mgr.execute_quarantine(active, reverify_master=True, progress_cb=self._set_status)
            self._set_busy(False)
            self.root.after(0, lambda: self._on_quarantine_done(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_quarantine_done(self, res: dict):
        q_dirs = "\n".join(res["quarantine_folders"]) or "—"
        msg = (
            f"عملیات قرنطینه ایمن با موفقیت پایان یافت!\n\n"
            f"• تعداد فایل منتقل‌شده: {res['moved_count']:,}\n"
            f"• حجم آزادشده (در قرنطینه): {format_size(res['total_bytes'])}\n"
            f"• موارد ردشده (ایمنی): {res['skipped_count']:,}\n"
            f"• خطاها: {len(res['errors'])}\n\n"
            f"پوشه(های) قرنطینه:\n{q_dirs}\n\n"
            f"فایل بازگردانی (Undo Manifest):\n{res['manifest_path']}\n\n"
            "حالا می‌توانید پوشه هدف (Collect) را باز کنید و ببینید فقط فایل‌های یکتا (مثل موسیقی‌ها) باقی مانده‌اند. پس از اطمینان کامل، پوشه _DRIVERADAR_QUARANTINE_ را دستی حذف کنید."
        )
        messagebox.showinfo("گزارش قرنطینه ایمن", msg)
        self._refresh_manifests_list()

    def _export_csv_ui(self):
        if not self.current_report:
            messagebox.showinfo("گزارشی موجود نیست", "ابتدا یک اسکن انجام دهید.")
            return
        path = filedialog.asksaveasfilename(
            title="ذخیره گزارش کامل اکسل (CSV)",
            defaultextension=".csv",
            filetypes=[("CSV File", "*.csv")],
            initialfile="DriveRadar_Report.csv",
        )
        if not path:
            return
        export_report_csv(self.current_report, path)
        messagebox.showinfo("ذخیره شد", f"گزارش با فرمت سازگار با اکسل فارسی ذخیره شد:\n{path}")

    # =========================================================================
    # TAB 2: UNIQUE FILES IN CLEANUP / COLLECT (RESCUE MUSIC & ASSETS)
    # =========================================================================
    def _build_tab_unique(self):
        info = tk.Frame(self.tab_unique, bg=BG_PANEL, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER)
        info.pack(fill="x", pady=(6, 6))
        tk.Label(
            info,
            text="محافظت از موسیقی‌ها و فایل‌های خاص داخل پوشه‌های Collect / Cleanup:\nتمامی فایل‌های زیر داخل پوشه‌های هدف پاک‌سازی پیدا شده‌اند ولی هیچ نسخه مشابهی از آن‌ها در پوشه‌های مرجع (Master) وجود ندارد؛ بنابراین برنامه هرگز آن‌ها را قرنطینه نمی‌کند.",
            bg=BG_PANEL, fg=ACCENT_TEAL, justify="right", font=(FONT_FAMILY, 9),
        ).pack(side="right")

        self._btn(info, "کپی کردن فایل‌های یکتا به یک پوشه نجات مجزا", self._rescue_unique_files, bg="#12302A", fg=ACCENT_TEAL, bold=True).pack(side="left", padx=4)
        self._btn(info, "باز کردن مسیر فایل", self._open_unique_folder).pack(side="left", padx=4)

        fr = tk.Frame(self.tab_unique, bg=BG_MAIN)
        fr.pack(fill="both", expand=True)

        cols_u = ("name", "ext", "size", "path")
        self.tree_unique = ttk.Treeview(fr, columns=cols_u, show="headings")
        self.tree_unique.heading("name", text="نام فایل یکتا")
        self.tree_unique.heading("ext", text="فرمت")
        self.tree_unique.heading("size", text="حجم")
        self.tree_unique.heading("path", text="مسیر کامل")

        self.tree_unique.column("name", width=260, anchor="w")
        self.tree_unique.column("ext", width=80, anchor="center")
        self.tree_unique.column("size", width=110, anchor="center")
        self.tree_unique.column("path", width=750, anchor="w")

        sb_y = ttk.Scrollbar(fr, orient="vertical", command=self.tree_unique.yview)
        sb_x = ttk.Scrollbar(fr, orient="horizontal", command=self.tree_unique.xview)
        self.tree_unique.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.tree_unique.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        fr.grid_rowconfigure(0, weight=1)
        fr.grid_columnconfigure(0, weight=1)

    def _open_unique_folder(self):
        if not self.current_report:
            return
        sel = self.tree_unique.selection()
        if not sel:
            return
        rec = self.current_report.unique_in_cleanup[int(sel[0])]
        open_in_explorer(rec.path)

    def _rescue_unique_files(self):
        if not self.current_report or not self.current_report.unique_in_cleanup:
            messagebox.showinfo("لیست خالی", "فایل یکتایی برای نجات در لیست وجود ندارد.")
            return
        dest_dir = filedialog.askdirectory(title="انتخاب پوشه مقصد برای کپی فایل‌های یکتای نجات‌یافته (مثلاً موسیقی‌های Collect)")
        if not dest_dir:
            return
        sel_ids = self.tree_unique.selection()
        targets = (
            [self.current_report.unique_in_cleanup[int(i)] for i in sel_ids]
            if sel_ids
            else self.current_report.unique_in_cleanup
        )
        confirm = messagebox.askyesno(
            "تایید کپی فایل‌های یکتا",
            f"تعداد {len(targets):,} فایل یکتا (با حفظ ساختار نسبی پوشه) در مسیر زیر کپی شوند؟\n{dest_dir}",
        )
        if not confirm:
            return

        self._set_busy(True)

        def worker():
            copied = 0
            errs = []
            total = len(targets)
            for idx, rec in enumerate(targets, start=1):
                self._set_status(f"کپی فایل‌های یکتا ({idx}/{total}): {rec.name}", (idx / total) * 100.0)
                rel = os.path.relpath(rec.path, rec.root_path)
                dst = os.path.join(dest_dir, os.path.basename(rec.root_path), rel)
                try:
                    os.makedirs(win_long_path(os.path.dirname(dst)), exist_ok=True)
                    shutil.copy2(win_long_path(rec.path), win_long_path(dst))
                    copied += 1
                except Exception as e:
                    errs.append(f"{rec.path}: {e}")
            self._set_busy(False)
            self.root.after(0, lambda: messagebox.showinfo("پایان کپی نجات", f"{copied:,} فایل یکتا با موفقیت کپی شد.\nخطاها: {len(errs)}"))

        threading.Thread(target=worker, daemon=True).start()

    # =========================================================================
    # TAB 3: SUSPECTED TRIMS & CAMERA NAME COLLISIONS (READ-ONLY SAFETY REVIEW)
    # =========================================================================
    def _build_tab_trims(self):
        info = tk.Frame(self.tab_trims, bg=BG_PANEL, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER)
        info.pack(fill="x", pady=(6, 6))
        tk.Label(
            info,
            text="بررسی ایمن همنام‌های غیرهمسان (راش‌های تریم‌شده پریمیر با هندل + تشابه اسمی دوربین مثل C0001.MP4):\nاین بخش صرفاً تحلیلی است و هیچ حذف خودکاری روی آن انجام نمی‌شود تا هرگز راش بلندتر یا راشِ یک روزِ دیگر اشتباهاً حذف نشود.",
            bg=BG_PANEL, fg=ACCENT_ORANGE, justify="right", font=(FONT_FAMILY, 9),
        ).pack(side="right")

        self._btn(info, "استخراج زمان ویدیوها با FFprobe (در صورت نصب)", self._probe_trim_durations, bg="#2A2412", fg=ACCENT_YELLOW, bold=True).pack(side="left", padx=4)
        self._btn(info, "باز کردن نسخه بزرگ‌تر (Master)", lambda: self._open_trim_folder(True)).pack(side="left", padx=4)
        self._btn(info, "باز کردن نسخه کوچک‌تر", lambda: self._open_trim_folder(False)).pack(side="left", padx=4)

        fr = tk.Frame(self.tab_trims, bg=BG_MAIN)
        fr.pack(fill="both", expand=True)

        cols_t = ("name", "l_size", "l_dur", "s_size", "s_dur", "ratio", "diag", "l_path", "s_path")
        self.tree_trims = ttk.Treeview(fr, columns=cols_t, show="headings")
        headers = [
            ("name", "نام فایل", 150),
            ("l_size", "حجم بزرگ‌تر", 90),
            ("l_dur", "زمان بزرگ‌تر", 80),
            ("s_size", "حجم کوچک‌تر", 90),
            ("s_dur", "زمان کوچک‌تر", 80),
            ("ratio", "نسبت حجم", 75),
            ("diag", "تشخیص هوشمند سیستم", 290),
            ("l_path", "مسیر راش بزرگ‌تر (نگه دار)", 260),
            ("s_path", "مسیر فایل کوچک‌تر", 260),
        ]
        for cid, txt, w in headers:
            self.tree_trims.heading(cid, text=txt)
            self.tree_trims.column(cid, width=w, anchor="center" if w < 100 else "w")

        sb_y = ttk.Scrollbar(fr, orient="vertical", command=self.tree_trims.yview)
        sb_x = ttk.Scrollbar(fr, orient="horizontal", command=self.tree_trims.xview)
        self.tree_trims.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.tree_trims.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        fr.grid_rowconfigure(0, weight=1)
        fr.grid_columnconfigure(0, weight=1)

    def _open_trim_folder(self, is_larger: bool):
        if not self.current_report:
            return
        sel = self.tree_trims.selection()
        if not sel:
            return
        t = self.current_report.suspected_trims[int(sel[0])]
        open_in_explorer(t.larger_file.path if is_larger else t.smaller_file.path)

    def _probe_trim_durations(self):
        if self.is_busy or not self.current_report or not self.current_report.suspected_trims:
            return
        if not shutil.which("ffprobe") and not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffprobe.exe")):
            messagebox.showinfo(
                "FFprobe یافت نشد",
                "برای خواندن مدت‌زمان دقیق کلیپ‌ها، فایل ffprobe.exe (از پکیج FFmpeg) را کنار برنامه بگذارید یا در PATH ویندوز قرار دهید.\nبدون آن هم مقایسه حجم و مسیر کاملاً فعال است.",
            )
            return

        self._set_busy(True)
        trims = self.current_report.suspected_trims

        def worker():
            total = len(trims)
            for idx, t in enumerate(trims, start=1):
                if self.cancel_event.is_set():
                    break
                self._set_status(f"استخراج زمان با FFprobe ({idx}/{total}): {t.filename}", (idx / total) * 100.0)
                t.larger_duration = probe_media_duration(t.larger_file.path)
                t.smaller_duration = probe_media_duration(t.smaller_file.path)
            self._set_busy(False)
            self.root.after(0, lambda: self._populate_report_ui(self.current_report))

        threading.Thread(target=worker, daemon=True).start()

    # =========================================================================
    # TAB 4: OFFLINE DRIVE CATALOG (FOR 14 DRIVES)
    # =========================================================================
    def _build_tab_catalog(self):
        top = tk.Frame(self.tab_catalog, bg=BG_PANEL, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER)
        top.pack(fill="x", pady=(6, 6))

        tk.Label(
            top,
            text="بانک اثرانگشت آفلاین هاردها (مناسب مدیریت ۱۴ هارد بدون نیاز به اتصال همزمان):\nهاردهای مرجع مثل H6 و H7 را یک‌بار در بانک ثبت کنید؛ سپس حتی وقتی در کمد هستند، هارد پرتابل (مثل Tr3) را وصل کرده و با بانک مقایسه کنید.",
            bg=BG_PANEL, fg=FG_PRIMARY, justify="right", font=(FONT_FAMILY, 9),
        ).pack(anchor="e", pady=(0, 8))

        btns = tk.Frame(top, bg=BG_PANEL)
        btns.pack(fill="x")

        self.var_cat_full_sha = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            btns,
            text="ثبت با SHA-256 کامل (قطعی ۱۰۰٪ — کندتر)",
            variable=self.var_cat_full_sha,
            style="Dark.TCheckbutton",
        ).pack(side="right", padx=8)

        self._btn(btns, "+ ثبت (Index) یک هارد در بانک", self._index_drive_ui, bg="#12302A", fg=ACCENT_TEAL, bold=True).pack(side="right", padx=4)
        self._btn(btns, "حذف هارد انتخاب‌شده از بانک", self._delete_drive_from_catalog).pack(side="right", padx=4)
        self._btn(btns, "🔍 مقایسه یک هارد/پوشه فعلی با کل بانک آفلاین", self._compare_against_catalog_ui, bg=ACCENT_YELLOW, fg="#000000", bold=True).pack(side="left", padx=4)

        # Drives table
        fr_d = tk.Frame(self.tab_catalog, bg=BG_MAIN)
        fr_d.pack(fill="x", pady=(0, 6))
        self.tree_cat_drives = ttk.Treeview(fr_d, columns=("label", "mode", "count", "size", "date", "path"), show="headings", height=5)
        for cid, txt, w in [
            ("label", "نام هارد (Label)", 160),
            ("mode", "دقت اثرانگشت", 130),
            ("count", "تعداد فایل", 100),
            ("size", "حجم ثبت‌شده", 110),
            ("date", "تاریخ ثبت", 140),
            ("path", "مسیر ثبت‌شده", 450),
        ]:
            self.tree_cat_drives.heading(cid, text=txt)
            self.tree_cat_drives.column(cid, width=w, anchor="center" if w < 200 else "w")
        self.tree_cat_drives.pack(fill="x")

        # Offline Comparison Results Header + Action Bar
        cat_hdr = tk.Frame(self.tab_catalog, bg=BG_MAIN)
        cat_hdr.pack(fill="x", pady=(4, 2))
        tk.Label(cat_hdr, text="نتایج مقایسه با بانک آفلاین (فایل‌هایی که نسخه آن‌ها روی هاردهای ثبت‌شده دیگر موجود است):", bg=BG_MAIN, fg=ACCENT_YELLOW, font=(FONT_FAMILY, 9, "bold")).pack(side="right")
        self._btn(cat_hdr, "قرنطینه موارد SHA-256 قطعی روی هارد فعلی", self._quarantine_offline_matches_ui, bg="#402020", fg=ACCENT_RED, bold=True).pack(side="left", padx=4)
        fr_m = tk.Frame(self.tab_catalog, bg=BG_MAIN)
        fr_m.pack(fill="both", expand=True)

        self.tree_cat_matches = ttk.Treeview(fr_m, columns=("name", "size", "local", "remote_drive", "remote_path", "ver"), show="headings")
        for cid, txt, w in [
            ("name", "نام فایل", 180),
            ("size", "حجم", 90),
            ("local", "مسیر روی هارد فعلی", 310),
            ("remote_drive", "موجود در هارد آفلاین", 130),
            ("remote_path", "مسیر روی هارد آفلاین", 320),
            ("ver", "سطح اطمینان", 160),
        ]:
            self.tree_cat_matches.heading(cid, text=txt)
            self.tree_cat_matches.column(cid, width=w, anchor="center" if w < 150 else "w")

        sb_y = ttk.Scrollbar(fr_m, orient="vertical", command=self.tree_cat_matches.yview)
        sb_x = ttk.Scrollbar(fr_m, orient="horizontal", command=self.tree_cat_matches.xview)
        self.tree_cat_matches.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        self.tree_cat_matches.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        fr_m.grid_rowconfigure(0, weight=1)
        fr_m.grid_columnconfigure(0, weight=1)

    def _refresh_catalog_drives(self):
        for i in self.tree_cat_drives.get_children():
            self.tree_cat_drives.delete(i)
        for d in self.catalog_db.list_drives():
            self.tree_cat_drives.insert(
                "", "end",
                values=(d["drive_label"], d["hash_mode"], f"{d['file_count']:,}", format_size(d["total_bytes"]), d["indexed_at"], d["root_path"])
            )

    def _index_drive_ui(self):
        if self.is_busy:
            return
        folder = filedialog.askdirectory(title="انتخاب هارد یا پوشه برای ثبت در بانک آفلاین")
        if not folder:
            return
        label = simpledialog.askstring("نام هارد", "نام دقیق هارد را وارد کنید (مثلاً: H6 یا H7 Backup):")
        if not label or not label.strip():
            return
        label = label.strip()
        full_sha = self.var_cat_full_sha.get()
        self.cancel_event.clear()
        self._set_busy(True)

        def worker():
            res = self.catalog_db.index_drive(label, folder, compute_full=full_sha, cancel_event=self.cancel_event, progress_cb=self._set_status)
            self._set_busy(False)
            self.root.after(0, self._refresh_catalog_drives)
            if not res.get("cancelled"):
                self.root.after(0, lambda: messagebox.showinfo("ثبت موفق", f"هارد «{label}» با {res['file_count']:,} فایل ({format_size(res['total_bytes'])}) در بانک ثبت شد."))

        threading.Thread(target=worker, daemon=True).start()

    def _delete_drive_from_catalog(self):
        sel = self.tree_cat_drives.selection()
        if not sel:
            return
        label = self.tree_cat_drives.item(sel[0], "values")[0]
        if messagebox.askyesno("حذف از بانک", f"آیا اطلاعات ثبت‌شده هارد «{label}» از دیتابیس حذف شود؟ (به فایل‌های واقعی دستی زده نمی‌شود)"):
            self.catalog_db.delete_drive(label)
            self._refresh_catalog_drives()

    def _compare_against_catalog_ui(self):
        if self.is_busy:
            return
        if not self.catalog_db.list_drives():
            messagebox.showwarning("بانک خالی است", "ابتدا حداقل یک هارد مرجع (مثل H6 یا H7) را در بانک ثبت کنید.")
            return
        folder = filedialog.askdirectory(title="انتخاب هارد یا پوشه‌ای که می‌خواهید با بانک مقایسه شود (مثلاً Tr3)")
        if not folder:
            return
        self.cancel_event.clear()
        self._set_busy(True)

        def worker():
            res = self.catalog_db.compare_folder_against_catalog(folder, cancel_event=self.cancel_event, progress_cb=self._set_status)
            self.offline_matches = res.get("matches", [])
            self._set_busy(False)
            self.root.after(0, lambda: self._populate_offline_matches(res))

        threading.Thread(target=worker, daemon=True).start()

    def _populate_offline_matches(self, res: dict):
        for i in self.tree_cat_matches.get_children():
            self.tree_cat_matches.delete(i)
        total_match_sz = 0
        for m in res.get("matches", []):
            rec = m["file"]
            total_match_sz += rec.size
            self.tree_cat_matches.insert(
                "", "end",
                values=(rec.name, format_size(rec.size), rec.path, m["matched_drive"], m["matched_path"], m["verification"])
            )
        unmatched = res.get("unmatched", [])
        unmatched_sz = sum(r.size for r in unmatched)
        messagebox.showinfo(
            "نتیجه مقایسه آفلاین",
            f"• فایل‌های دارای نسخه قطعی در بانک آفلاین: {len(res.get('matches', [])):,} فایل ({format_size(total_match_sz)})\n"
            f"• فایل‌های یکتا (نبوده در بانک — نیاز به بکاپ!): {len(unmatched):,} فایل ({format_size(unmatched_sz)})",
        )

    def _quarantine_offline_matches_ui(self):
        if self.is_busy or not self.offline_matches:
            messagebox.showinfo("لیست خالی", "ابتدا مقایسه آفلاین را اجرا کنید تا فایل‌های دارای نسخه مرجع شناسایی شوند.")
            return
        safe_pairs = []
        skipped_unverified = 0
        for idx, m in enumerate(self.offline_matches, start=1):
            rec = m["file"]
            if rec.is_protected:
                skipped_unverified += 1
                continue
            if not m.get("sha256"):
                skipped_unverified += 1
                continue
            remote_stub = FileRecord(
                path=f"[{m['matched_drive']}] {m['matched_path']}",
                name=rec.name,
                ext=rec.ext,
                size=rec.size,
                mtime=rec.mtime,
                root_path=m["matched_drive"],
                role="MASTER",
                full_hash=m["sha256"],
            )
            safe_pairs.append(
                DuplicatePair(
                    group_id=idx,
                    sha256=m["sha256"],
                    size=rec.size,
                    master=remote_stub,
                    duplicate=rec,
                    selected=True,
                    reason=f"تطبیق SHA-256 کامل با هارد آفلاین {m['matched_drive']}",
                )
            )
        if not safe_pairs:
            messagebox.showwarning(
                "غیرقابل قرنطینه خودکار",
                "هیچ فایلی با تایید SHA-256 کامل (و غیرمحافظت‌شده) برای قرنطینه وجود ندارد.\nبرای قرنطینه آفلاین، هارد مرجع باید با تیک «SHA-256 کامل» در بانک ثبت شده باشد.",
            )
            return

        total_sz = sum(p.size for p in safe_pairs)
        confirm = messagebox.askyesno(
            "تایید قرنطینه بر اساس بانک آفلاین",
            f"تعداد {len(safe_pairs):,} فایل با تطبیق ۱۰۰٪ SHA-256 (حجم: {format_size(total_sz)}) به پوشه قرنطینه (_DRIVERADAR_QUARANTINE_) روی همین هارد منتقل شوند؟\n"
            f"(تعداد {skipped_unverified:,} فایل پروژه/سند یا بدون SHA-256 کامل به‌صورت ایمن رد شدند.)\n\n"
            "هشدار ایمنی: قبل از حذف دستی پوشه قرنطینه، مطمئن شوید هارد مرجع آفلاین سالم و در دسترس است.",
        )
        if not confirm:
            return

        self._set_busy(True)

        def worker():
            res = self.quarantine_mgr.execute_quarantine(safe_pairs, reverify_master=False, progress_cb=self._set_status)
            self._set_busy(False)
            self.root.after(0, lambda: self._on_quarantine_done(res))

        threading.Thread(target=worker, daemon=True).start()

    # =========================================================================
    # TAB 5: 1-CLICK UNDO / ROLLBACK QUARANTINE
    # =========================================================================
    def _build_tab_undo(self):
        top = tk.Frame(self.tab_undo, bg=BG_PANEL, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER)
        top.pack(fill="x", pady=(6, 6))

        tk.Label(
            top,
            text="بازگردانی کامل قرنطینه (1-Click Undo):\nهر بار که فایل‌های تکراری را به قرنطینه منتقل می‌کنید، یک فایل مانیفست در پوشه manifests ذخیره می‌شود. هر زمان خواستید می‌توانید با یک کلیک همه فایل‌ها را به جای دقیق قبلی برگردانید.",
            bg=BG_PANEL, fg=ACCENT_TEAL, justify="right", font=(FONT_FAMILY, 9),
        ).pack(anchor="e", pady=(0, 8))

        btns = tk.Frame(top, bg=BG_PANEL)
        btns.pack(fill="x")
        self._btn(btns, "بروزرسانی لیست مانیفست‌ها", self._refresh_manifests_list).pack(side="right", padx=4)
        self._btn(btns, "انتخاب دستی فایل undo_manifest.json ...", self._browse_and_undo, bg="#252535", fg=ACCENT_YELLOW).pack(side="right", padx=4)
        self._btn(btns, "↩ بازگردانی کامل مانیفست انتخاب‌شده", self._undo_selected_manifest, bg="#12302A", fg=ACCENT_TEAL, bold=True).pack(side="left", padx=4)

        fr = tk.Frame(self.tab_undo, bg=BG_MAIN)
        fr.pack(fill="both", expand=True)
        self.tree_manifests = ttk.Treeview(fr, columns=("file", "path"), show="headings")
        self.tree_manifests.heading("file", text="نام فایل بازگردانی (Manifest)")
        self.tree_manifests.heading("path", text="مسیر کامل")
        self.tree_manifests.column("file", width=280, anchor="w")
        self.tree_manifests.column("path", width=850, anchor="w")
        self.tree_manifests.pack(fill="both", expand=True)

        self._refresh_manifests_list()

    def _refresh_manifests_list(self):
        for i in self.tree_manifests.get_children():
            self.tree_manifests.delete(i)
        mdir = self.quarantine_mgr.app_manifests_dir
        if not os.path.exists(mdir):
            return
        files = sorted([f for f in os.listdir(mdir) if f.endswith(".json")], reverse=True)
        for f in files:
            self.tree_manifests.insert("", "end", values=(f, os.path.join(mdir, f)))

    def _browse_and_undo(self):
        path = filedialog.askopenfilename(title="انتخاب فایل undo_manifest.json", filetypes=[("JSON Manifest", "*.json")])
        if path:
            self._run_undo(path)

    def _undo_selected_manifest(self):
        sel = self.tree_manifests.selection()
        if not sel:
            messagebox.showinfo("انتخاب نشده", "یک فایل مانیفست از لیست انتخاب کنید.")
            return
        path = self.tree_manifests.item(sel[0], "values")[1]
        self._run_undo(path)

    def _run_undo(self, manifest_path: str):
        if self.is_busy:
            return
        if not messagebox.askyesno("تایید بازگردانی", f"همه فایل‌های ثبت‌شده در مانیفست زیر به مسیر دقیق اولیه برگردانده شوند؟\n{manifest_path}"):
            return
        self._set_busy(True)

        def worker():
            res = self.quarantine_mgr.undo_quarantine(manifest_path, progress_cb=self._set_status)
            self._set_busy(False)
            self.root.after(
                0,
                lambda: messagebox.showinfo(
                    "نتیجه بازگردانی",
                    f"تعداد {res['restored_count']:,} از {res['total_entries']:,} فایل با موفقیت به مسیر اولیه بازگردانده شد.\nخطاها: {len(res['errors'])}",
                ),
            )

        threading.Thread(target=worker, daemon=True).start()


def main():
    # Sharp DPI rendering on Windows 10/11
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    app = DriveRadarApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
