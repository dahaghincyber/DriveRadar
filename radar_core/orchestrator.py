# -*- coding: utf-8 -*-
"""Drive-Swap Traffic Controller: SQLite-persisted state machine.

Phase 1 - Fleet Discovery:
    Register expected drive names and map them by hardware volume serial as the
    user plugs each drive in. Progress is shown as mapped/total drives.

Phase 2 - Minimized-Swap Execution Queue:
    Approved actions are grouped into batches that minimize drive swaps:
    * Phase A (Batch A): single-drive operations first (atomic same-drive moves
      into ``_DRIVERADAR_QUARANTINE_<timestamp>`` with JSON undo manifests).
    * Phase B (Batch B): two-drive operations (streaming copy + full SHA-256
      verification; MOVE_PROJECT quarantines source files only after each
      destination copy passes full SHA-256 verification; nothing is ever
      hard-deleted).

Every completed file unit is persisted in SQLite, so a power loss or USB
disconnect mid-job safely resumes from the exact next file once the required
drives are reconnected.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import drive_identity
from .ai_bridge import ALLOWED_ACTIONS
from .mapper import QUARANTINE_PREFIX, win_long_path
from .radar_engine import compute_full_sha256, compute_quick_hash, format_size


class OrchestratorError(Exception):
    """Base error for the drive-swap orchestrator."""


class DrivesNotConnectedError(OrchestratorError):
    def __init__(self, missing_serials: List[str]):
        self.missing_serials = list(missing_serials)
        super().__init__(
            "Required drive(s) not connected: " + ", ".join(self.missing_serials)
        )


class DriveDisconnectedError(OrchestratorError):
    """Raised when a required drive disappears mid-execution."""


class UnsafeOverwriteError(OrchestratorError):
    """Raised when an operation would overwrite a larger master/trimmed clip."""


class DestinationConflictError(OrchestratorError):
    """Raised when a destination file exists with different content and overwrite is off."""


class VerificationError(OrchestratorError):
    """Raised when full SHA-256 verification fails."""


DESTRUCTIVE_FLAGS = {
    "hard_delete",
    "permanent_delete",
    "delete_files",
    "delete_source",
    "delete_source_folder",
    "force_delete",
    "permanent",
    "wipe",
    "erase",
}


@dataclass
class BatchRunResult:
    batch_id: int
    status: str
    completed_files: int = 0
    total_files: int = 0
    operations_done: int = 0
    operations_total: int = 0
    manifest_path: str = ""
    error: str = ""
    resumed: bool = False

    def to_dict(self) -> Dict:
        return {
            "batch_id": self.batch_id,
            "status": self.status,
            "completed_files": self.completed_files,
            "total_files": self.total_files,
            "operations_done": self.operations_done,
            "operations_total": self.operations_total,
            "manifest_path": self.manifest_path,
            "error": self.error,
            "resumed": self.resumed,
        }


class Orchestrator:
    def __init__(
        self,
        db_path: str,
        app_dir: Optional[str] = None,
        manifests_dir: Optional[str] = None,
        connected_provider: Optional[Callable[[], List[drive_identity.DriveInfo]]] = None,
    ):
        self.db_path = db_path
        self.app_dir = app_dir or os.path.dirname(os.path.abspath(db_path))
        self.manifests_dir = manifests_dir or os.path.join(self.app_dir, "manifests")
        os.makedirs(self.manifests_dir, exist_ok=True)
        self.connected_provider = connected_provider or (lambda: drive_identity.list_drives())
        self._init_db()

    # -- DB helpers -------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        from .radar_engine import open_sqlite_connection

        return open_sqlite_connection(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS fleet_drives (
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
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS batches (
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
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS operations (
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
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS operation_files (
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
                    expected_quick_hash TEXT DEFAULT '',
                    status TEXT DEFAULT 'pending',
                    copy_done INTEGER DEFAULT 0,
                    verify_done INTEGER DEFAULT 0,
                    quarantine_done INTEGER DEFAULT 0,
                    error TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ops_batch ON operations(batch_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_opfiles_op ON operation_files(op_id)")
            # Backward-compatible migration for existing databases.
            opfile_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(operation_files)").fetchall()
            }
            if "expected_quick_hash" not in opfile_cols:
                conn.execute("ALTER TABLE operation_files ADD COLUMN expected_quick_hash TEXT DEFAULT ''")

    # -- connected drives -------------------------------------------------
    def _current_drives(self) -> List[drive_identity.DriveInfo]:
        try:
            return list(self.connected_provider() or [])
        except Exception:
            return []

    def _connected_map(self) -> Dict[str, drive_identity.DriveInfo]:
        return {d.volume_serial.upper(): d for d in self._current_drives()}

    # -- Phase 1: fleet discovery ----------------------------------------
    def register_drive(
        self,
        display_name: str,
        volume_serial: Optional[str] = None,
        label: str = "",
        total_bytes: int = 0,
        free_bytes: int = 0,
    ) -> Dict:
        name = (display_name or "").strip()
        if not name:
            raise ValueError("display_name is required")
        serial = (volume_serial or "").strip().upper() or None
        now = datetime.now().isoformat()
        with self._connect() as conn:
            existing_name = conn.execute(
                "SELECT * FROM fleet_drives WHERE display_name = ?", (name,)
            ).fetchone()
            existing_serial = None
            if serial:
                existing_serial = conn.execute(
                    "SELECT * FROM fleet_drives WHERE volume_serial = ?", (serial,)
                ).fetchone()
            if existing_name is not None:
                if serial and existing_serial is not None and existing_serial["id"] != existing_name["id"]:
                    raise ValueError(f"Volume serial {serial} is already bound to '{existing_serial['display_name']}'.")
                mapped_at = existing_name["mapped_at"] or (now if serial else "")
                conn.execute(
                    "UPDATE fleet_drives SET volume_serial = COALESCE(?, volume_serial), label = CASE WHEN ? <> '' THEN ? ELSE label END, "
                    "total_bytes = CASE WHEN ?>0 THEN ? ELSE total_bytes END, free_bytes = CASE WHEN ?>0 THEN ? ELSE free_bytes END, "
                    "mapped_at = ?, last_seen_at = CASE WHEN ? THEN ? ELSE last_seen_at END WHERE id = ?",
                    (
                        serial, label, label, total_bytes, total_bytes, free_bytes, free_bytes,
                        mapped_at, 1 if serial else 0, now, existing_name["id"],
                    ),
                )
                row_id = existing_name["id"]
            elif existing_serial is not None:
                mapped_at = existing_serial["mapped_at"] or now
                conn.execute(
                    "UPDATE fleet_drives SET display_name = ?, label = CASE WHEN ? <> '' THEN ? ELSE label END, "
                    "total_bytes = CASE WHEN ?>0 THEN ? ELSE total_bytes END, free_bytes = CASE WHEN ?>0 THEN ? ELSE free_bytes END, "
                    "mapped_at = ?, last_seen_at = ? WHERE id = ?",
                    (name, label, label, total_bytes, total_bytes, free_bytes, free_bytes, mapped_at, now, existing_serial["id"]),
                )
                row_id = existing_serial["id"]
            else:
                cur = conn.execute(
                    "INSERT INTO fleet_drives(display_name, volume_serial, label, total_bytes, free_bytes, mapped_at, last_seen_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (name, serial, label, int(total_bytes), int(free_bytes), now if serial else "", now if serial else ""),
                )
                row_id = cur.lastrowid
        return self._get_fleet_row(row_id)

    def bind_drive(
        self,
        display_name: str,
        volume_serial: str,
        label: str = "",
        total_bytes: int = 0,
        free_bytes: int = 0,
    ) -> Dict:
        serial = (volume_serial or "").strip().upper()
        if not serial:
            raise ValueError("volume_serial is required")
        return self.register_drive(
            display_name, volume_serial=serial, label=label,
            total_bytes=total_bytes, free_bytes=free_bytes,
        )

    def map_connected(
        self,
        connected: Optional[List[drive_identity.DriveInfo]] = None,
        auto_register: bool = True,
        bind_pending_label: bool = True,
    ) -> List[Dict]:
        drives = list(connected) if connected is not None else self._current_drives()
        now = datetime.now().isoformat()
        mapped: List[Dict] = []
        for d in drives:
            serial = d.volume_serial.upper()
            label = d.label or ""
            found_id: Optional[int] = None
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT * FROM fleet_drives WHERE volume_serial = ?", (serial,)
                ).fetchone()
                if row is None and bind_pending_label and label:
                    row = conn.execute(
                        "SELECT * FROM fleet_drives WHERE volume_serial IS NULL AND lower(display_name) = lower(?)",
                        (label,),
                    ).fetchone()
                if row is not None:
                    conn.execute(
                        "UPDATE fleet_drives SET volume_serial = ?, label = ?, total_bytes = ?, free_bytes = ?, "
                        "mapped_at = CASE WHEN mapped_at IS NULL OR mapped_at = '' THEN ? ELSE mapped_at END, "
                        "last_seen_at = ? WHERE id = ?",
                        (
                            serial, label, int(d.total_bytes), int(d.free_bytes), now, now, row["id"],
                        ),
                    )
                    found_id = row["id"]
            if found_id is not None:
                mapped.append(self._get_fleet_row(found_id))
                continue
            if not auto_register:
                continue
            name = label.strip() if label.strip() else f"Drive {d.letter or serial[-4:]}"
            try:
                mapped.append(self.register_drive(
                    name, volume_serial=serial, label=label,
                    total_bytes=d.total_bytes, free_bytes=d.free_bytes,
                ))
            except ValueError:
                # display name already exists for another row; use serial-suffixed fallback
                mapped.append(self.register_drive(
                    f"{name} ({serial[-4:]})", volume_serial=serial, label=label,
                    total_bytes=d.total_bytes, free_bytes=d.free_bytes,
                ))
        return mapped

    def record_scan(
        self,
        volume_serial: str,
        display_name: Optional[str] = None,
        label: str = "",
        total_bytes: int = 0,
        free_bytes: int = 0,
        file_count: int = 0,
        total_indexed_bytes: int = 0,
        last_scan_at: Optional[str] = None,
    ) -> Dict:
        serial = (volume_serial or "").strip().upper()
        if not serial:
            raise ValueError("volume_serial is required")
        now = datetime.now().isoformat()
        scan_at = last_scan_at or now
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM fleet_drives WHERE volume_serial = ?", (serial,)
            ).fetchone()
            if row is None:
                name_candidate = (display_name or label or f"Drive {serial[-4:]}").strip()
                existing_name = conn.execute(
                    "SELECT id FROM fleet_drives WHERE display_name = ?", (name_candidate,)
                ).fetchone()
                if existing_name is not None:
                    name_candidate = f"{name_candidate} ({serial[-4:]})"
                cur = conn.execute(
                    "INSERT INTO fleet_drives(display_name, volume_serial, label, total_bytes, free_bytes, mapped_at, last_seen_at, last_scan_at, file_count, total_indexed_bytes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        name_candidate, serial, label, int(total_bytes), int(free_bytes),
                        now, now, scan_at, int(file_count), int(total_indexed_bytes),
                    ),
                )
                row_id = cur.lastrowid
            else:
                row_id = row["id"]
                conn.execute(
                    "UPDATE fleet_drives SET label = CASE WHEN ? <> '' THEN ? ELSE label END, "
                    "total_bytes = CASE WHEN ?>0 THEN ? ELSE total_bytes END, "
                    "free_bytes = CASE WHEN ?>0 THEN ? ELSE free_bytes END, "
                    "display_name = CASE WHEN ? IS NOT NULL AND ? <> '' THEN ? ELSE display_name END, "
                    "mapped_at = CASE WHEN mapped_at IS NULL OR mapped_at = '' THEN ? ELSE mapped_at END, "
                    "last_seen_at = ?, last_scan_at = ?, file_count = ?, total_indexed_bytes = ? WHERE id = ?",
                    (
                        label, label, total_bytes, total_bytes, free_bytes, free_bytes,
                        display_name, display_name or "", display_name or "",
                        now, now, scan_at, int(file_count), int(total_indexed_bytes), row_id,
                    ),
                )
        return self._get_fleet_row(row_id)

    def _get_fleet_row(self, row_id: int) -> Dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM fleet_drives WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            return {}
        d = dict(row)
        d["is_mapped"] = bool(d.get("volume_serial"))
        d["is_scanned"] = bool(d.get("last_scan_at"))
        return d

    def get_fleet(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM fleet_drives ORDER BY id").fetchall()
        out: List[Dict] = []
        for row in rows:
            d = dict(row)
            d["is_mapped"] = bool(d.get("volume_serial"))
            d["is_scanned"] = bool(d.get("last_scan_at"))
            out.append(d)
        return out

    def get_fleet_progress(
        self, connected: Optional[List[drive_identity.DriveInfo]] = None
    ) -> Dict:
        rows = self.get_fleet()
        total = len(rows)
        mapped = sum(1 for r in rows if r.get("volume_serial"))
        scanned = sum(1 for r in rows if r.get("last_scan_at"))
        pending_names = [
            r["display_name"] for r in rows if not r.get("volume_serial")
        ]
        connected_serials = {
            d.volume_serial.upper()
            for d in (connected if connected is not None else self._current_drives())
        }
        pending_connected = [
            r["display_name"] for r in rows
            if r.get("volume_serial") and r["volume_serial"].upper() not in connected_serials
        ]
        return {
            "total": total,
            "mapped": mapped,
            "scanned": scanned,
            "pending_names": pending_names,
            "offline_mapped_names": pending_connected,
            "mapped_label": f"{mapped}/{total}",
            "mapped_pct": round((mapped / total) * 100.0, 1) if total else 0.0,
            "connected_count": len(connected_serials),
        }

    # -- serial resolution ------------------------------------------------
    def _resolve_serial(self, ref: Any) -> str:
        s = str(ref or "").strip()
        if not s:
            raise ValueError("Drive reference is required")
        up = s.upper()
        low = s.lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT volume_serial FROM fleet_drives WHERE upper(volume_serial) = ? OR lower(display_name) = ? OR lower(label) = ? LIMIT 1",
                (up, low, low),
            ).fetchone()
            if row and row["volume_serial"]:
                return row["volume_serial"].upper()
            try:
                drow = conn.execute(
                    "SELECT volume_serial FROM drives WHERE upper(volume_serial) = ? OR lower(label) = ? LIMIT 1",
                    (up, low),
                ).fetchone()
                if drow:
                    return drow["volume_serial"].upper()
            except sqlite3.OperationalError:
                pass
        connected = self._connected_map()
        if up in connected:
            return up
        raise ValueError(f"Unknown drive reference: {s}")

    # -- Phase 2: enqueue & batching -------------------------------------
    def _normalize_action(self, action: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(action, dict):
            raise ValueError("Action must be an object")
        for key in action.keys():
            if str(key).lower() in DESTRUCTIVE_FLAGS and bool(action.get(key)):
                raise ValueError(f"Destructive flag '{key}' is forbidden (no hard deletes).")
        action_type = str(action.get("action") or action.get("action_type") or "").strip().upper()
        if action_type not in ALLOWED_ACTIONS:
            raise ValueError(f"Unsupported action: {action_type or '(missing)'}")
        if action_type == "QUARANTINE_DUPLICATES":
            files = action.get("files") or []
            if not isinstance(files, list) or not files:
                raise ValueError("QUARANTINE_DUPLICATES requires a non-empty 'files' list")
            action_v_method = str(action.get("verification_method") or "").strip()
            action_quick = str(action.get("quick_hash") or "").strip()
            master_raw = action.get("master") if isinstance(action.get("master"), dict) else None
            master_info: Optional[Dict[str, Any]] = None
            if master_raw:
                m_serial_raw = master_raw.get("volume_serial")
                m_serial = self._resolve_serial(m_serial_raw) if m_serial_raw else ""
                master_info = {
                    "volume_serial": m_serial,
                    "rel_path": str(master_raw.get("rel_path") or "").replace("\\", "/").strip("/"),
                    "full_path": str(master_raw.get("full_path") or ""),
                    "size": int(master_raw.get("size", action.get("size", 0)) or 0),
                    "quick_hash": str(master_raw.get("quick_hash") or action_quick or "").strip(),
                }
            by_serial: Dict[str, List[Dict]] = {}
            for f in files:
                if not isinstance(f, dict):
                    raise ValueError("Each quarantine file entry must be an object")
                serial_raw = f.get("volume_serial") or f.get("source_drive") or action.get("source_drive")
                if not serial_raw:
                    raise ValueError("Quarantine file entry is missing volume_serial")
                serial = self._resolve_serial(serial_raw)
                rel = str(f.get("rel_path") or "").replace("\\", "/").strip("/")
                full_path = str(f.get("full_path") or f.get("source_path") or "")
                if not rel and full_path:
                    rel = os.path.basename(full_path)
                sha = str(f.get("sha256") or action.get("sha256") or "").strip()
                qh = str(f.get("quick_hash") or action_quick or "").strip()
                if not sha and not qh:
                    raise ValueError(
                        "QUARANTINE_DUPLICATES requires a full SHA-256 value or verified quick_hash"
                    )
                by_serial.setdefault(serial, []).append(
                    {
                        "volume_serial": serial,
                        "rel_path": rel,
                        "full_path": full_path,
                        "size": int(f.get("size", action.get("size", 0)) or 0),
                        "sha256": sha,
                        "quick_hash": qh,
                    }
                )
            ops: List[Dict[str, Any]] = []
            for serial, subset in by_serial.items():
                has_sha = bool(subset[0]["sha256"])
                v_method = action_v_method or ("full_sha256" if has_sha else "quick_hash")
                op_payload: Dict[str, Any] = {
                    "action": "QUARANTINE_DUPLICATES",
                    "volume_serial": serial,
                    "cluster_id": action.get("cluster_id"),
                    "sha256": subset[0]["sha256"],
                    "quick_hash": subset[0]["quick_hash"],
                    "verification_method": v_method,
                    "size": int(action.get("size", subset[0]["size"]) or subset[0]["size"] or 0),
                    "files": subset,
                    "reason": str(action.get("reason", "") or ""),
                    "requires_full_sha256": has_sha,
                }
                if master_info is not None:
                    op_payload["master"] = master_info
                ops.append(op_payload)
            return ops

        src_ref = action.get("source_drive")
        dst_ref = action.get("dest_drive")
        if not src_ref or not dst_ref:
            raise ValueError(f"{action_type} requires source_drive and dest_drive")
        src_serial = self._resolve_serial(src_ref)
        dst_serial = self._resolve_serial(dst_ref)
        src_path = str(action.get("source_path") or "").replace("\\", "/").strip("/")
        dst_path = str(action.get("dest_path") or "").replace("\\", "/").strip("/")
        if not src_path:
            raise ValueError(f"{action_type} requires source_path")
        payload = {
            "action": action_type,
            "source_drive": src_serial,
            "dest_drive": dst_serial,
            "source_path": src_path,
            "dest_path": dst_path,
            "source_is_dir": action.get("source_is_dir"),
            "expected_sha256": str(action.get("expected_sha256") or ""),
            "source_size": int(action.get("source_size", 0) or 0),
            "overwrite": bool(action.get("overwrite", False)) if action_type == "COPY_BACKUP" else False,
            "quarantine_source_after_verify": action_type == "MOVE_PROJECT",
            "requires_full_sha256": True,
            "reason": str(action.get("reason", "") or ""),
        }
        if action_type == "RESCUE_UNIQUE":
            payload["protected"] = True
        return [payload]

    def enqueue_actions(self, actions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Persist approved actions and auto-batch them to minimize drive swaps."""
        normalized_ops: List[Dict[str, Any]] = []
        for act in actions:
            normalized_ops.extend(self._normalize_action(act))

        # Group operations by (phase, required serials tuple).
        grouped: Dict[Tuple[str, Tuple[str, ...]], List[Dict[str, Any]]] = {}
        for op in normalized_ops:
            if op["action"] == "QUARANTINE_DUPLICATES":
                req_set = {op["volume_serial"].upper()}
                # For quick-hash verified clusters, ensure the master drive is connected
                # too so master existence, size, and quick_hash can be verified before moving.
                master_info = op.get("master") or {}
                if not op.get("sha256") and master_info.get("volume_serial"):
                    req_set.add(str(master_info["volume_serial"]).upper())
                required = tuple(sorted(req_set))
            else:
                required = tuple(sorted({op["source_drive"].upper(), op["dest_drive"].upper()}))
            phase = "A" if len(required) == 1 else "B"
            grouped.setdefault((phase, required), []).append(op)

        # Sort: all single-drive (Phase A) batches first, then two-drive batches.
        ordered_keys = sorted(grouped.keys(), key=lambda k: (0 if k[0] == "A" else 1, k[1]))
        now = datetime.now().isoformat()
        created_batch_ids: List[int] = []
        with self._connect() as conn:
            for key in ordered_keys:
                phase, required = key
                ops = grouped[key]
                batch_type = "single" if len(required) == 1 else "two_drive"
                cur = conn.execute(
                    "INSERT INTO batches(phase, batch_type, required_serials, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
                    (phase, batch_type, json.dumps(list(required)), now),
                )
                batch_id = cur.lastrowid
                created_batch_ids.append(batch_id)
                for op in ops:
                    conn.execute(
                        "INSERT INTO operations(batch_id, action_type, payload, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
                        (batch_id, op["action"], json.dumps(op, ensure_ascii=False), now),
                    )
        return {
            "batch_ids": created_batch_ids,
            "batches": self.get_batches(),
            "operations_queued": len(normalized_ops),
        }

    # -- queue inspection / readiness ------------------------------------
    def get_batches(self, connected: Optional[List[drive_identity.DriveInfo]] = None) -> List[Dict]:
        drives = list(connected) if connected is not None else self._current_drives()
        conn_serials = {d.volume_serial.upper() for d in drives}
        with self._connect() as conn:
            batch_rows = conn.execute(
                "SELECT * FROM batches ORDER BY CASE phase WHEN 'A' THEN 0 ELSE 1 END, id"
            ).fetchall()
            op_rows = conn.execute("SELECT * FROM operations ORDER BY id").fetchall()
            file_rows = conn.execute("SELECT op_id, status FROM operation_files").fetchall()

        op_counts: Dict[int, Dict[str, int]] = {}
        for f in file_rows:
            bucket = op_counts.setdefault(f["op_id"], {"total": 0, "done": 0, "failed": 0})
            bucket["total"] += 1
            if f["status"] in ("done", "skipped"):
                bucket["done"] += 1
            elif f["status"] == "failed":
                bucket["failed"] += 1

        ops_by_batch: Dict[int, List[Dict]] = {}
        for op in op_rows:
            payload = {}
            try:
                payload = json.loads(op["payload"] or "{}")
            except Exception:
                payload = {}
            result = {}
            try:
                result = json.loads(op["result"] or "{}")
            except Exception:
                result = {}
            summary = {
                "id": op["id"],
                "batch_id": op["batch_id"],
                "action_type": op["action_type"],
                "status": op["status"],
                "error": op["error"] or "",
                "result": result,
                "cluster_id": payload.get("cluster_id"),
                "source_drive": payload.get("source_drive"),
                "dest_drive": payload.get("dest_drive"),
                "source_path": payload.get("source_path")
                or (payload.get("files", [{}])[0].get("rel_path") if payload.get("files") else ""),
                "dest_path": payload.get("dest_path", ""),
                "reason": payload.get("reason", ""),
                "file_counts": op_counts.get(op["id"], {"total": 0, "done": 0, "failed": 0}),
            }
            if payload.get("files"):
                summary["files"] = [
                    {"volume_serial": f.get("volume_serial"), "rel_path": f.get("rel_path"), "size": f.get("size", 0)}
                    for f in payload.get("files", [])
                ]
            ops_by_batch.setdefault(op["batch_id"], []).append(summary)

        batches: List[Dict] = []
        for row in batch_rows:
            try:
                required = json.loads(row["required_serials"] or "[]")
            except Exception:
                required = []
            required = [str(s).upper() for s in required]
            missing = [s for s in required if s not in conn_serials]
            ops = ops_by_batch.get(row["id"], [])
            total_files = sum(o["file_counts"]["total"] for o in ops)
            done_files = sum(o["file_counts"]["done"] for o in ops)
            failed_files = sum(o["file_counts"]["failed"] for o in ops)
            status = row["status"]
            ready = len(missing) == 0
            can_start = ready and status in ("pending", "paused")
            batches.append(
                {
                    "id": row["id"],
                    "phase": row["phase"],
                    "batch_type": row["batch_type"],
                    "required_serials": required,
                    "status": status,
                    "created_at": row["created_at"],
                    "started_at": row["started_at"],
                    "completed_at": row["completed_at"],
                    "manifest_path": row["manifest_path"] or "",
                    "last_error": row["last_error"] or "",
                    "ready": ready,
                    "can_start": can_start,
                    "missing_serials": missing,
                    "operations": ops,
                    "operations_total": len(ops),
                    "operations_done": sum(1 for o in ops if o["status"] in ("done", "skipped")),
                    "files_total": total_files,
                    "files_done": done_files,
                    "files_failed": failed_files,
                    "connected_serials": sorted(conn_serials),
                }
            )
        return batches

    # -- execution --------------------------------------------------------
    def _ensure_connected(self, required: Tuple[str, ...]) -> Dict[str, drive_identity.DriveInfo]:
        cmap = self._connected_map()
        missing = [s for s in required if s.upper() not in cmap]
        if missing:
            raise DriveDisconnectedError(
                "Drive disconnected or not connected: " + ", ".join(missing)
            )
        return cmap

    def _get_batch_row(self, batch_id: int) -> Optional[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()

    def _update_batch(self, batch_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        vals = list(fields.values()) + [batch_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE batches SET {cols} WHERE id = ?", vals)

    def _update_op(self, op_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        vals = list(fields.values()) + [op_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE operations SET {cols} WHERE id = ?", vals)

    def _update_op_file(self, file_id: int, **fields) -> None:
        if not fields:
            return
        fields.setdefault("updated_at", datetime.now().isoformat())
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        vals = list(fields.values()) + [file_id]
        with self._connect() as conn:
            conn.execute(f"UPDATE operation_files SET {cols} WHERE id = ?", vals)

    def _ensure_batch_manifest(self, batch_row: sqlite3.Row) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            types = [
                r["action_type"]
                for r in conn.execute(
                    "SELECT DISTINCT action_type FROM operations WHERE batch_id = ?",
                    (batch_row["id"],),
                ).fetchall()
            ]
        needs_manifest = any(t in ("QUARANTINE_DUPLICATES", "MOVE_PROJECT") for t in types)
        if not needs_manifest:
            return None

        manifest_path = batch_row["manifest_path"] or ""
        if manifest_path and os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    data.setdefault("entries", [])
                    data.setdefault("skipped", [])
                    data.setdefault("errors", [])
                    return {"path": manifest_path, "data": data}
            except Exception:
                pass

        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        if not manifest_path:
            manifest_path = os.path.join(
                self.manifests_dir, f"undo_manifest_{timestamp}_batch{batch_row['id']}.json"
            )
        else:
            m = re.search(r"undo_manifest_(\d{8}_\d{6})", os.path.basename(manifest_path))
            if m:
                timestamp = m.group(1)
        data = {
            "tool": "DriveRadar",
            "version": "3.0",
            "schema_version": "1.0",
            "timestamp": timestamp,
            "created_at": now.isoformat(),
            "batch_id": batch_row["id"],
            "moved_count": 0,
            "total_bytes_quarantined": 0,
            "entries": [],
            "skipped": [],
            "errors": [],
        }
        self._save_manifest(manifest_path, data)
        self._update_batch(batch_row["id"], manifest_path=manifest_path)
        return {"path": manifest_path, "data": data}

    @staticmethod
    def _save_manifest(manifest_path: str, data: Dict[str, Any]) -> None:
        parent = os.path.dirname(os.path.abspath(manifest_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        data["moved_count"] = len(data.get("entries", []))
        data["total_bytes_quarantined"] = sum(int(e.get("size", 0)) for e in data.get("entries", []))
        tmp = manifest_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, manifest_path)

    def _append_manifest_entry(self, manifest_ctx: Optional[Dict[str, Any]], entry: Dict[str, Any]) -> None:
        if manifest_ctx is None:
            raise OrchestratorError("Quarantine operation requires an undo manifest.")
        data = manifest_ctx["data"]
        entries = data.setdefault("entries", [])
        for e in entries:
            if (
                e.get("quarantine_path") == entry.get("quarantine_path")
                and e.get("original_path") == entry.get("original_path")
            ):
                return
        entries.append(entry)
        self._save_manifest(manifest_ctx["path"], data)

    def _unique_quarantine_path(self, desired: str, seq: int) -> str:
        if not os.path.exists(win_long_path(desired)):
            return desired
        stem, ext = os.path.splitext(desired)
        candidate = f"{stem}__dup{seq}{ext}"
        n = seq
        while os.path.exists(win_long_path(candidate)):
            n += 1
            candidate = f"{stem}__dup{n}{ext}"
        return candidate

    def _move_to_quarantine(self, source_path: str, quarantine_path: str, seq: int) -> str:
        src_lp = win_long_path(source_path)
        if not os.path.exists(src_lp):
            raise FileNotFoundError(source_path)
        q_dest = self._unique_quarantine_path(quarantine_path, seq)
        os.makedirs(win_long_path(os.path.dirname(q_dest)), exist_ok=True)
        shutil.move(src_lp, win_long_path(q_dest))
        return q_dest

    # -- expansion --------------------------------------------------------
    def _walk_source_dir(self, root_dir: str) -> List[str]:
        """Return sorted posix relative paths of all files under ``root_dir``."""
        root_abs = os.path.abspath(root_dir)
        files: List[str] = []
        visited = {os.path.normcase(os.path.realpath(root_abs))}
        stack: List[Tuple[str, str]] = [(root_abs, "")]
        while stack:
            cur, rel_base = stack.pop()
            try:
                with os.scandir(win_long_path(cur)) as it:
                    entries = list(it)
            except OSError as exc:
                raise OrchestratorError(f"Cannot read source folder {cur}: {exc}") from exc
            subdirs: List[Tuple[str, str]] = []
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                attrs = getattr(st, "st_file_attributes", 0)
                if attrs & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
                    continue
                name = entry.name
                child_path = os.path.join(cur, name)
                child_rel = f"{rel_base}/{name}" if rel_base else name
                if entry.is_dir(follow_symlinks=False):
                    if name.lower().startswith(QUARANTINE_PREFIX.lower()):
                        continue
                    key = os.path.normcase(os.path.realpath(child_path))
                    if key in visited:
                        continue
                    visited.add(key)
                    subdirs.append((child_path, child_rel))
                elif entry.is_file(follow_symlinks=False):
                    files.append(child_rel)
            for sd in reversed(subdirs):
                stack.append(sd)
        files.sort()
        return files

    @staticmethod
    def _effective_dest_rel(source_name: str, dest_rel: str, dest_root: str, is_dir: bool = False) -> str:
        dest_rel = (dest_rel or "").replace("\\", "/").strip("/")
        if is_dir:
            return dest_rel
        if not dest_rel:
            return source_name
        last = dest_rel.rsplit("/", 1)[-1]
        dest_phys = os.path.join(dest_root, *[p for p in dest_rel.split("/") if p])
        if os.path.isdir(dest_phys):
            return f"{dest_rel}/{source_name}".strip("/")
        if os.path.splitext(last)[1] == "":
            return f"{dest_rel}/{source_name}".strip("/")
        return dest_rel

    def _expand_operation(
        self,
        op_row: sqlite3.Row,
        connected: Dict[str, drive_identity.DriveInfo],
        quarantine_timestamp: str,
    ) -> int:
        payload = json.loads(op_row["payload"] or "{}")
        action_type = op_row["action_type"]
        op_id = op_row["id"]
        rows: List[Dict[str, Any]] = []

        if action_type == "QUARANTINE_DUPLICATES":
            for f in payload.get("files", []):
                serial = str(f.get("volume_serial") or payload.get("volume_serial") or "").upper()
                drive = connected.get(serial)
                if drive is None:
                    raise DriveDisconnectedError(f"Drive disconnected: {serial}")
                rel = str(f.get("rel_path") or "").replace("\\", "/").strip("/")
                if not rel and f.get("full_path"):
                    rel = os.path.relpath(f["full_path"], drive.mount_point).replace("\\", "/")
                src_path = os.path.join(drive.mount_point, *[p for p in rel.split("/") if p])
                q_dir = os.path.join(drive.mount_point, f"{QUARANTINE_PREFIX}{quarantine_timestamp}")
                q_path = os.path.join(q_dir, *[p for p in rel.split("/") if p])
                rows.append(
                    {
                        "source_drive": serial,
                        "source_rel": rel,
                        "source_path": src_path,
                        "dest_drive": serial,
                        "dest_rel": rel,
                        "dest_path": q_path,
                        "quarantine_path": q_path,
                        "size": int(f.get("size", 0) or 0),
                        "expected_sha256": str(f.get("sha256") or payload.get("sha256") or ""),
                        "expected_quick_hash": str(f.get("quick_hash") or payload.get("quick_hash") or ""),
                    }
                )
        else:
            src_serial = str(payload.get("source_drive") or "").upper()
            dst_serial = str(payload.get("dest_drive") or "").upper()
            src_drive = connected.get(src_serial)
            dst_drive = connected.get(dst_serial)
            if src_drive is None:
                raise DriveDisconnectedError(f"Drive disconnected: {src_serial}")
            if dst_drive is None:
                raise DriveDisconnectedError(f"Drive disconnected: {dst_serial}")
            src_rel = str(payload.get("source_path") or "").replace("\\", "/").strip("/")
            dst_rel_base = str(payload.get("dest_path") or "").replace("\\", "/").strip("/")
            src_phys = os.path.join(src_drive.mount_point, *[p for p in src_rel.split("/") if p])
            is_dir = payload.get("source_is_dir")
            if is_dir is None:
                is_dir = os.path.isdir(win_long_path(src_phys))
            else:
                is_dir = bool(is_dir) or os.path.isdir(win_long_path(src_phys))

            q_ts = quarantine_timestamp
            if is_dir:
                if not os.path.isdir(win_long_path(src_phys)):
                    raise OrchestratorError(f"Source folder not found: {src_phys}")
                rel_files = self._walk_source_dir(src_phys)
                for inside in rel_files:
                    src_rel_file = f"{src_rel}/{inside}" if src_rel else inside
                    src_path = os.path.join(src_drive.mount_point, *src_rel_file.split("/"))
                    dest_rel_file = f"{dst_rel_base}/{inside}".strip("/") if dst_rel_base else inside
                    dest_path = os.path.join(dst_drive.mount_point, *dest_rel_file.split("/"))
                    q_path = (
                        os.path.join(src_drive.mount_point, f"{QUARANTINE_PREFIX}{q_ts}", *src_rel_file.split("/"))
                        if action_type == "MOVE_PROJECT"
                        else ""
                    )
                    try:
                        size = os.path.getsize(win_long_path(src_path))
                    except OSError:
                        size = 0
                    rows.append(
                        {
                            "source_drive": src_serial,
                            "source_rel": src_rel_file,
                            "source_path": src_path,
                            "dest_drive": dst_serial,
                            "dest_rel": dest_rel_file,
                            "dest_path": dest_path,
                            "quarantine_path": q_path,
                            "size": size,
                            "expected_sha256": "",
                        }
                    )
            else:
                if not os.path.isfile(win_long_path(src_phys)):
                    raise OrchestratorError(f"Source file not found: {src_phys}")
                src_name = os.path.basename(src_rel)
                dest_rel_file = self._effective_dest_rel(src_name, dst_rel_base, dst_drive.mount_point)
                dest_path = os.path.join(dst_drive.mount_point, *dest_rel_file.split("/"))
                q_path = (
                    os.path.join(src_drive.mount_point, f"{QUARANTINE_PREFIX}{q_ts}", *src_rel.split("/"))
                    if action_type == "MOVE_PROJECT"
                    else ""
                )
                rows.append(
                    {
                        "source_drive": src_serial,
                        "source_rel": src_rel,
                        "source_path": src_phys,
                        "dest_drive": dst_serial,
                        "dest_rel": dest_rel_file,
                        "dest_path": dest_path,
                        "quarantine_path": q_path,
                        "size": os.path.getsize(win_long_path(src_phys)),
                        "expected_sha256": str(payload.get("expected_sha256") or ""),
                    }
                )

        if rows:
            now_iso = datetime.now().isoformat()
            with self._connect() as conn:
                existing = conn.execute(
                    "SELECT COUNT(*) AS n FROM operation_files WHERE op_id = ?", (op_id,)
                ).fetchone()["n"]
                if existing == 0:
                    for seq, r in enumerate(rows):
                        conn.execute(
                            """
                            INSERT INTO operation_files (
                                op_id, seq, source_drive, source_rel, source_path,
                                dest_drive, dest_rel, dest_path, quarantine_path,
                                size, expected_sha256, expected_quick_hash, status, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                            """,
                            (
                                op_id, seq, r["source_drive"], r["source_rel"], r["source_path"],
                                r["dest_drive"], r["dest_rel"], r["dest_path"], r["quarantine_path"],
                                r["size"], r["expected_sha256"], r.get("expected_quick_hash", ""), now_iso,
                            ),
                        )
        self._update_op(op_id, expanded=1)
        return len(rows)

    # -- verified copy ----------------------------------------------------
    def _copy_file_verified(
        self,
        src_path: str,
        dst_path: str,
        expected_sha256: Optional[str] = None,
        overwrite: bool = False,
        cancel_event: Optional[threading.Event] = None,
        chunk_size: int = 4 * 1024 * 1024,
    ) -> Dict[str, Any]:
        """Streaming copy + full SHA-256 verification; never overwrites a larger file."""
        src_lp = win_long_path(src_path)
        if not os.path.isfile(src_lp):
            raise FileNotFoundError(src_path)
        src_size = os.path.getsize(src_lp)
        dst_lp = win_long_path(dst_path)

        if os.path.exists(dst_lp):
            if os.path.isdir(dst_lp):
                raise DestinationConflictError(f"Destination is a directory: {dst_path}")
            dst_size = os.path.getsize(dst_lp)
            src_sha = compute_full_sha256(src_path, cancel_event=cancel_event)
            if src_sha is None:
                raise VerificationError("Copy cancelled during source hashing")
            if expected_sha256 and src_sha.lower() != expected_sha256.lower():
                raise VerificationError(
                    f"Source SHA-256 changed or does not match expected value: {src_path}"
                )
            dst_sha = compute_full_sha256(dst_path, cancel_event=cancel_event)
            if dst_sha is not None and dst_sha == src_sha:
                return {"sha256": src_sha, "size": src_size, "verified": True, "skipped_existing": True}
            if dst_size > src_size:
                raise UnsafeOverwriteError(
                    f"Refusing to overwrite larger file ({format_size(dst_size)}) at {dst_path} "
                    f"with smaller source ({format_size(src_size)})."
                )
            if not overwrite:
                raise DestinationConflictError(
                    f"Destination already exists with different content: {dst_path}"
                )

        parent = os.path.dirname(os.path.abspath(dst_path))
        if parent:
            os.makedirs(win_long_path(parent), exist_ok=True)
        tmp_path = dst_path + f".driveradar_tmp_{os.getpid()}_{threading.get_ident()}"
        tmp_lp = win_long_path(tmp_path)
        h = hashlib.sha256()
        copied = 0
        try:
            with open(src_lp, "rb") as fin, open(tmp_lp, "wb") as fout:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise VerificationError("Copy cancelled")
                    chunk = fin.read(chunk_size)
                    if not chunk:
                        break
                    h.update(chunk)
                    fout.write(chunk)
                    copied += len(chunk)
                fout.flush()
                try:
                    os.fsync(fout.fileno())
                except OSError:
                    pass
            if copied != src_size:
                raise VerificationError(
                    f"Source size changed during copy ({copied} != {src_size}): {src_path}"
                )
            src_sha = h.hexdigest()
            if expected_sha256 and src_sha.lower() != expected_sha256.lower():
                raise VerificationError(
                    f"Source SHA-256 mismatch before commit: {src_path}"
                )
            dst_sha = compute_full_sha256(tmp_path, cancel_event=cancel_event)
            if dst_sha is None:
                raise VerificationError("Copy cancelled during destination verification")
            if dst_sha != src_sha:
                raise VerificationError(
                    f"Destination SHA-256 verification failed for {dst_path}"
                )
            # Re-check overwrite guard against a larger file that may have appeared.
            if os.path.exists(dst_lp) and os.path.getsize(dst_lp) > src_size:
                raise UnsafeOverwriteError(
                    f"Refusing to overwrite larger file at {dst_path} with smaller source."
                )
            os.replace(tmp_lp, dst_lp)
            return {"sha256": src_sha, "size": src_size, "verified": True, "skipped_existing": False}
        finally:
            try:
                if os.path.exists(tmp_lp):
                    os.remove(tmp_lp)
            except OSError:
                pass

    def _resolve_master_path(
        self,
        master_info: Dict[str, Any],
        connected: Optional[Dict[str, drive_identity.DriveInfo]] = None,
    ) -> Optional[str]:
        if not master_info:
            return None
        m_serial = str(master_info.get("volume_serial") or "").upper()
        m_rel = str(master_info.get("rel_path") or "").replace("\\", "/").strip("/")
        m_full = str(master_info.get("full_path") or "")
        cmap = connected if connected is not None else self._connected_map()
        if m_serial and m_serial in cmap and m_rel:
            cand = os.path.join(cmap[m_serial].mount_point, *[p for p in m_rel.split("/") if p])
            if os.path.isfile(win_long_path(cand)):
                return cand
        if m_full and os.path.isfile(win_long_path(m_full)):
            return m_full
        return None

    # -- per-file state machine ------------------------------------------
    def _execute_quarantine_row(
        self,
        op_row: sqlite3.Row,
        payload: Dict[str, Any],
        frow: sqlite3.Row,
        manifest_ctx: Optional[Dict[str, Any]],
        connected: Optional[Dict[str, drive_identity.DriveInfo]] = None,
    ) -> None:
        src_path = frow["source_path"]
        q_path = frow["quarantine_path"]
        expected = (frow["expected_sha256"] or payload.get("sha256") or "").strip()
        try:
            row_qh = frow["expected_quick_hash"] or ""
        except (IndexError, KeyError):
            row_qh = ""
        expected_qh = (row_qh or payload.get("quick_hash") or "").strip()
        expected_size = int(frow["size"] or payload.get("size") or 0)
        v_method = str(payload.get("verification_method") or ("full_sha256" if expected else "quick_hash"))
        src_exists = os.path.isfile(win_long_path(src_path))
        q_exists = os.path.isfile(win_long_path(q_path))

        if not src_exists and q_exists:
            q_size = os.path.getsize(win_long_path(q_path))
            if expected:
                sha = compute_full_sha256(q_path)
                if sha and sha.lower() != expected.lower():
                    raise VerificationError(f"Quarantined file hash mismatch: {q_path}")
                entry = {
                    "op_id": op_row["id"],
                    "action_type": "QUARANTINE_DUPLICATES",
                    "original_path": src_path,
                    "quarantine_path": q_path,
                    "size": q_size,
                    "sha256": expected,
                    "verification_method": v_method,
                    "reason": payload.get("reason", ""),
                }
            elif expected_qh:
                if expected_size > 0 and q_size != expected_size:
                    raise VerificationError(f"Quarantined file size mismatch: {q_path}")
                qh = compute_quick_hash(q_path)
                if qh.lower() != expected_qh.lower():
                    raise VerificationError(f"Quarantined file quick hash mismatch: {q_path}")
                entry = {
                    "op_id": op_row["id"],
                    "action_type": "QUARANTINE_DUPLICATES",
                    "original_path": src_path,
                    "quarantine_path": q_path,
                    "size": q_size,
                    "sha256": "",
                    "quick_hash": qh,
                    "verification_method": v_method,
                    "reason": payload.get("reason", ""),
                }
            else:
                raise VerificationError(f"No verification hash available for quarantined file: {q_path}")
            self._append_manifest_entry(manifest_ctx, entry)
            self._update_op_file(
                frow["id"], status="done", quarantine_done=1, copy_done=1, verify_done=1,
                size=q_size, error="",
            )
            return

        if not src_exists:
            raise OrchestratorError(f"Quarantine source missing: {src_path}")

        if expected:
            # Mandatory full SHA-256 re-verification right before the move.
            sha = compute_full_sha256(src_path)
            if sha is None or sha.lower() != expected.lower():
                raise VerificationError(
                    f"Full SHA-256 verification failed for duplicate quarantine: {src_path}"
                )
            actual_q = self._move_to_quarantine(src_path, q_path, frow["seq"])
            size = frow["size"] or os.path.getsize(win_long_path(actual_q))
            self._append_manifest_entry(
                manifest_ctx,
                {
                    "op_id": op_row["id"],
                    "action_type": "QUARANTINE_DUPLICATES",
                    "original_path": src_path,
                    "quarantine_path": actual_q,
                    "size": int(size),
                    "sha256": sha,
                    "verification_method": v_method,
                    "reason": payload.get("reason", ""),
                },
            )
            self._update_op_file(
                frow["id"], status="done", quarantine_done=1, copy_done=1, verify_done=1,
                quarantine_path=actual_q, dest_path=actual_q, size=int(size), error="",
            )
            return

        # Quick-hash verified cluster (quick_hash_large / quick_hash):
        # verify both source duplicate and master still exist on disk, share the
        # exact byte size, and match the recorded 3-point quick hash before moving.
        if not expected_qh:
            raise VerificationError(
                "Full SHA-256 or verified 3-point quick hash is required for duplicate quarantine."
            )
        master_info = payload.get("master") or {}
        master_path = self._resolve_master_path(master_info, connected=connected)
        if not master_path:
            raise VerificationError(
                f"Master file missing or unreachable; refusing quick-hash quarantine of {src_path}"
            )
        src_size = os.path.getsize(win_long_path(src_path))
        master_size = os.path.getsize(win_long_path(master_path))
        if src_size != master_size:
            raise VerificationError(
                f"Size mismatch between duplicate ({src_size} B) and master ({master_size} B): {src_path}"
            )
        if expected_size > 0 and src_size != expected_size:
            raise VerificationError(
                f"Source size changed ({src_size} != {expected_size}): {src_path}"
            )
        src_qh = compute_quick_hash(src_path)
        if src_qh.lower() != expected_qh.lower():
            raise VerificationError(
                f"Quick hash verification failed for duplicate quarantine source: {src_path}"
            )
        master_qh = compute_quick_hash(master_path)
        if master_qh.lower() != expected_qh.lower():
            raise VerificationError(
                f"Quick hash verification failed for master file: {master_path}"
            )
        actual_q = self._move_to_quarantine(src_path, q_path, frow["seq"])
        self._append_manifest_entry(
            manifest_ctx,
            {
                "op_id": op_row["id"],
                "action_type": "QUARANTINE_DUPLICATES",
                "original_path": src_path,
                "quarantine_path": actual_q,
                "master_path": master_path,
                "size": int(src_size),
                "sha256": "",
                "quick_hash": src_qh,
                "verification_method": v_method,
                "reason": payload.get("reason", ""),
            },
        )
        self._update_op_file(
            frow["id"], status="done", quarantine_done=1, copy_done=1, verify_done=1,
            quarantine_path=actual_q, dest_path=actual_q, size=int(src_size), error="",
        )

    def _execute_copy_like_row(
        self,
        op_row: sqlite3.Row,
        payload: Dict[str, Any],
        frow: sqlite3.Row,
        manifest_ctx: Optional[Dict[str, Any]],
        connected: Dict[str, drive_identity.DriveInfo],
    ) -> None:
        action_type = op_row["action_type"]
        src_path = frow["source_path"]
        dst_path = frow["dest_path"]
        q_path = frow["quarantine_path"]
        expected = (frow["expected_sha256"] or payload.get("expected_sha256") or "").strip()
        if action_type != "COPY_BACKUP":
            overwrite = False
        else:
            overwrite = bool(payload.get("overwrite", False))

        if frow["status"] in ("done", "skipped"):
            return

        src_exists = os.path.isfile(win_long_path(src_path))
        dst_exists = os.path.isfile(win_long_path(dst_path))
        q_exists = bool(q_path) and os.path.isfile(win_long_path(q_path))

        # Recovery for MOVE_PROJECT interrupted after source was quarantined.
        if action_type == "MOVE_PROJECT" and not src_exists and q_exists:
            q_sha = compute_full_sha256(q_path)
            if not q_sha:
                raise VerificationError("Could not hash quarantined source file.")
            if expected and q_sha.lower() != expected.lower():
                raise VerificationError("Quarantined source hash mismatch.")
            if not dst_exists:
                raise OrchestratorError(f"Source is quarantined but destination copy is missing: {dst_path}")
            dst_sha = compute_full_sha256(dst_path)
            if dst_sha is None or dst_sha != q_sha:
                raise VerificationError("Destination copy does not match quarantined source SHA-256.")
            self._append_manifest_entry(
                manifest_ctx,
                {
                    "op_id": op_row["id"],
                    "action_type": "MOVE_PROJECT",
                    "original_path": src_path,
                    "quarantine_path": q_path,
                    "dest_path": dst_path,
                    "size": os.path.getsize(win_long_path(q_path)),
                    "sha256": q_sha,
                    "reason": payload.get("reason", ""),
                },
            )
            self._update_op_file(
                frow["id"], status="done", copy_done=1, verify_done=1, quarantine_done=1,
                size=os.path.getsize(win_long_path(dst_path)), error="",
            )
            return

        if not src_exists:
            raise OrchestratorError(f"Source file missing: {src_path}")

        if not frow["copy_done"]:
            copy_res = self._copy_file_verified(
                src_path, dst_path, expected_sha256=expected or None, overwrite=overwrite
            )
            sha = copy_res["sha256"]
            size = copy_res["size"]
            new_status = "copied" if action_type == "MOVE_PROJECT" else "done"
            self._update_op_file(
                frow["id"],
                copy_done=1,
                verify_done=1,
                status=new_status,
                size=int(size),
                expected_sha256=sha,
                error="",
            )
            frow = self._reload_op_file(frow["id"])
            expected = sha
            if action_type != "MOVE_PROJECT":
                return
        else:
            # Resume after interrupted copy: re-verify destination full SHA-256.
            if not dst_exists:
                # Destination missing; restart copy.
                copy_res = self._copy_file_verified(
                    src_path, dst_path, expected_sha256=expected or None, overwrite=overwrite
                )
                expected = copy_res["sha256"]
                self._update_op_file(
                    frow["id"], copy_done=1, verify_done=1, status="copied",
                    size=int(copy_res["size"]), expected_sha256=expected, error="",
                )
                frow = self._reload_op_file(frow["id"])
            else:
                src_sha = compute_full_sha256(src_path)
                dst_sha = compute_full_sha256(dst_path)
                if not src_sha or not dst_sha or src_sha != dst_sha:
                    if action_type == "MOVE_PROJECT":
                        raise VerificationError(
                            "Resume check failed: destination does not match source SHA-256; source not quarantined."
                        )
                    # For COPY_BACKUP/RESCUE, re-copy safely.
                    copy_res = self._copy_file_verified(
                        src_path, dst_path, expected_sha256=src_sha or (expected or None),
                        overwrite=True,
                    )
                    expected = copy_res["sha256"]
                    self._update_op_file(
                        frow["id"], copy_done=1, verify_done=1, status="done",
                        size=int(copy_res["size"]), expected_sha256=expected, error="",
                    )
                    return
                expected = dst_sha
                self._update_op_file(
                    frow["id"], verify_done=1, expected_sha256=expected, error="",
                )
                frow = self._reload_op_file(frow["id"])
                if action_type != "MOVE_PROJECT":
                    self._update_op_file(frow["id"], status="done")
                    return

        if action_type == "MOVE_PROJECT":
            # Full SHA-256 verification gate BEFORE any source quarantine action.
            dst_sha = compute_full_sha256(dst_path)
            src_sha = compute_full_sha256(src_path)
            if not dst_sha or not src_sha:
                raise VerificationError("Could not compute full SHA-256 for move verification.")
            if dst_sha != src_sha:
                raise VerificationError(
                    "Guardrail: destination full SHA-256 does not match source; source quarantine refused."
                )
            if expected and dst_sha.lower() != expected.lower():
                raise VerificationError("Guardrail: destination SHA-256 mismatch; source quarantine refused.")
            self._update_op_file(frow["id"], verify_done=1, expected_sha256=dst_sha)

            # Copy passed full SHA-256 verification -> quarantine source (never hard delete).
            if not frow["quarantine_done"]:
                if q_exists:
                    raise OrchestratorError(f"Quarantine destination already exists: {q_path}")
                actual_q = self._move_to_quarantine(src_path, q_path, frow["seq"])
                self._append_manifest_entry(
                    manifest_ctx,
                    {
                        "op_id": op_row["id"],
                        "action_type": "MOVE_PROJECT",
                        "original_path": src_path,
                        "quarantine_path": actual_q,
                        "dest_path": dst_path,
                        "size": int(frow["size"] or os.path.getsize(win_long_path(actual_q))),
                        "sha256": dst_sha,
                        "reason": payload.get("reason", ""),
                    },
                )
                self._update_op_file(
                    frow["id"], status="done", quarantine_done=1, quarantine_path=actual_q,
                    dest_path=dst_path, error="",
                )
            else:
                self._update_op_file(frow["id"], status="done", error="")

    def _reload_op_file(self, file_id: int) -> sqlite3.Row:
        with self._connect() as conn:
            return conn.execute("SELECT * FROM operation_files WHERE id = ?", (file_id,)).fetchone()

    def execute_batch(
        self,
        batch_id: int,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Execute a batch with file-level resumability.

        If a required drive disconnects mid-job, progress is persisted and the
        batch becomes ``paused``; calling ``execute_batch`` again after the drives
        are reconnected resumes from the exact next unfinished file.
        """
        batch = self._get_batch_row(batch_id)
        if batch is None:
            raise OrchestratorError(f"Batch {batch_id} not found")
        required = tuple(str(s).upper() for s in json.loads(batch["required_serials"] or "[]"))
        connected = self._connected_map()
        missing = [s for s in required if s not in connected]
        if missing:
            raise DrivesNotConnectedError(missing)

        if batch["status"] == "completed":
            result = self._batch_result(batch_id, status="completed", resumed=False)
            return result.to_dict()

        was_started = batch["status"] in ("in_progress", "paused") or bool(batch["started_at"])
        if not batch["started_at"]:
            self._update_batch(batch_id, started_at=datetime.now().isoformat())
        self._update_batch(batch_id, status="in_progress", last_error="")

        manifest_ctx = self._ensure_batch_manifest(batch)

        with self._connect() as conn:
            op_rows = conn.execute(
                "SELECT * FROM operations WHERE batch_id = ? ORDER BY id", (batch_id,)
            ).fetchall()

        try:
            for op_row in op_rows:
                if cancel_event is not None and cancel_event.is_set():
                    self._update_batch(batch_id, status="paused", last_error="Cancelled by user")
                    return self._batch_result(batch_id, status="paused", resumed=was_started, error="Cancelled by user").to_dict()
                if op_row["status"] in ("done", "skipped"):
                    continue
                payload = json.loads(op_row["payload"] or "{}")
                self._update_op(op_row["id"], status="in_progress", error="")

                # Ensure required drives for this operation are still connected.
                if op_row["action_type"] == "QUARANTINE_DUPLICATES":
                    op_req_set = {
                        str(f.get("volume_serial") or payload.get("volume_serial")).upper()
                        for f in payload.get("files", [])
                    }
                    master_info = payload.get("master") or {}
                    if not payload.get("sha256") and master_info.get("volume_serial"):
                        op_req_set.add(str(master_info["volume_serial"]).upper())
                    op_required = tuple(sorted(s for s in op_req_set if s))
                else:
                    op_required = tuple(sorted({str(payload.get("source_drive")).upper(), str(payload.get("dest_drive")).upper()}))
                connected = self._ensure_connected(tuple(s for s in op_required if s))

                if not op_row["expanded"]:
                    if progress_cb:
                        progress_cb("Expanding operation", 0.0, op_row["action_type"])
                    q_ts = ""
                    if manifest_ctx is not None:
                        q_ts = str(manifest_ctx["data"].get("timestamp") or "")
                        if not op_row["quarantine_timestamp"]:
                            self._update_op(op_row["id"], quarantine_timestamp=q_ts)
                    else:
                        q_ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                        if not op_row["quarantine_timestamp"]:
                            self._update_op(op_row["id"], quarantine_timestamp=q_ts)
                            q_ts = q_ts
                    if op_row["quarantine_timestamp"]:
                        q_ts = op_row["quarantine_timestamp"]
                    self._expand_operation(op_row, connected, q_ts)

                with self._connect() as conn:
                    file_rows = conn.execute(
                        "SELECT * FROM operation_files WHERE op_id = ? ORDER BY seq", (op_row["id"],)
                    ).fetchall()

                if not file_rows:
                    self._update_op(
                        op_row["id"], status="done", completed_at=datetime.now().isoformat(),
                        result=json.dumps({"empty": True}),
                    )
                    continue

                for frow in file_rows:
                    if cancel_event is not None and cancel_event.is_set():
                        self._update_batch(batch_id, status="paused", last_error="Cancelled by user")
                        return self._batch_result(batch_id, status="paused", resumed=was_started, error="Cancelled by user").to_dict()
                    if frow["status"] in ("done", "skipped"):
                        continue

                    # Live plug/unplug safety check before every file unit.
                    connected = self._ensure_connected(tuple(s for s in op_required if s))
                    if progress_cb:
                        progress_cb(
                            f"{op_row['action_type']}",
                            0.0,
                            f"{frow['source_rel']} -> {frow['dest_rel']}",
                        )
                    try:
                        if op_row["action_type"] == "QUARANTINE_DUPLICATES":
                            self._execute_quarantine_row(op_row, payload, frow, manifest_ctx, connected=connected)
                        else:
                            self._execute_copy_like_row(
                                op_row, payload, frow, manifest_ctx, connected
                            )
                    except DriveDisconnectedError:
                        raise
                    except Exception as exc:
                        self._update_op_file(frow["id"], status="failed", error=str(exc))
                        self._update_op(
                            op_row["id"], status="failed", error=str(exc),
                            completed_at=datetime.now().isoformat(),
                        )
                        self._update_batch(batch_id, status="failed", last_error=str(exc))
                        return self._batch_result(
                            batch_id, status="failed", resumed=was_started, error=str(exc)
                        ).to_dict()

                # All file units for this operation finished.
                self._update_op(
                    op_row["id"],
                    status="done",
                    completed_at=datetime.now().isoformat(),
                    result=json.dumps({"files": len(file_rows)}),
                )

        except DriveDisconnectedError as exc:
            self._update_batch(batch_id, status="paused", last_error=str(exc))
            return self._batch_result(
                batch_id, status="paused", resumed=was_started, error=str(exc)
            ).to_dict()

        # All operations finished?
        with self._connect() as conn:
            not_done = conn.execute(
                "SELECT COUNT(*) AS n FROM operations WHERE batch_id = ? AND status NOT IN ('done','skipped')",
                (batch_id,),
            ).fetchone()["n"]
        if not_done == 0:
            self._update_batch(
                batch_id, status="completed", completed_at=datetime.now().isoformat(), last_error=""
            )
            return self._batch_result(batch_id, status="completed", resumed=was_started).to_dict()
        self._update_batch(batch_id, status="paused", last_error="Unfinished operations remain")
        return self._batch_result(batch_id, status="paused", resumed=was_started).to_dict()

    def _batch_result(self, batch_id: int, status: str, resumed: bool = False, error: str = "") -> BatchRunResult:
        with self._connect() as conn:
            batch = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
            ops = conn.execute("SELECT id, status FROM operations WHERE batch_id = ?", (batch_id,)).fetchall()
            fr = conn.execute(
                "SELECT of.status FROM operation_files of "
                "JOIN operations o ON o.id = of.op_id WHERE o.batch_id = ?",
                (batch_id,),
            ).fetchall()
            total_files = len(fr)
            done_files = sum(1 for r in fr if r["status"] in ("done", "skipped"))
        return BatchRunResult(
            batch_id=batch_id,
            status=status,
            completed_files=done_files,
            total_files=total_files,
            operations_done=sum(1 for o in ops if o["status"] in ("done", "skipped")),
            operations_total=len(ops),
            manifest_path=(batch["manifest_path"] if batch else "") or "",
            error=error,
            resumed=resumed,
        )

    # -- undo -------------------------------------------------------------
    def list_manifests(self) -> List[Dict]:
        items: List[Dict] = []
        if not os.path.isdir(self.manifests_dir):
            return items
        for fn in sorted(os.listdir(self.manifests_dir), reverse=True):
            if not fn.endswith(".json"):
                continue
            full = os.path.join(self.manifests_dir, fn)
            try:
                with open(full, "r", encoding="utf-8") as f:
                    data = json.load(f)
                items.append(
                    {
                        "filename": fn,
                        "path": full,
                        "created_at": (data.get("created_at") or "")[:19].replace("T", " "),
                        "timestamp": data.get("timestamp", ""),
                        "moved_count": int(data.get("moved_count", len(data.get("entries", [])))),
                        "total_bytes": int(data.get("total_bytes_quarantined", 0)),
                        "total_size_fmt": format_size(int(data.get("total_bytes_quarantined", 0))),
                        "undone_at": data.get("undone_at", ""),
                        "batch_id": data.get("batch_id"),
                    }
                )
            except Exception:
                items.append(
                    {
                        "filename": fn, "path": full, "created_at": "—", "timestamp": "",
                        "moved_count": 0, "total_bytes": 0, "total_size_fmt": "—",
                        "undone_at": "", "batch_id": None,
                    }
                )
        return items

    def undo_manifest(
        self,
        manifest_path: str,
        progress_cb: Optional[Callable[[str, float, str], None]] = None,
    ) -> Dict:
        """Restore every quarantined file listed in a 1-click undo manifest."""
        with open(win_long_path(manifest_path), "r", encoding="utf-8") as f:
            manifest = json.load(f)
        entries = manifest.get("entries", [])
        restored = 0
        already = 0
        errors: List[str] = []
        total = len(entries)
        for idx, entry in enumerate(entries, start=1):
            orig = entry.get("original_path", "")
            qpath = entry.get("quarantine_path", "")
            if progress_cb and total > 0:
                progress_cb("Restoring quarantined files", (idx / total) * 100.0, os.path.basename(orig))
            if not qpath or not os.path.exists(win_long_path(qpath)):
                if os.path.exists(win_long_path(orig)):
                    already += 1
                    continue
                errors.append(f"Quarantined file not found: {qpath}")
                continue
            if os.path.exists(win_long_path(orig)):
                errors.append(f"Original path already exists: {orig}")
                continue
            try:
                parent = os.path.dirname(os.path.abspath(orig))
                if parent:
                    os.makedirs(win_long_path(parent), exist_ok=True)
                shutil.move(win_long_path(qpath), win_long_path(orig))
                restored += 1
                # Mark the persisted operation file row as undone so it can be re-run safely.
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE operation_files SET status = 'undone', copy_done = 0, verify_done = 0, "
                        "quarantine_done = 0, updated_at = ? WHERE quarantine_path = ?",
                        (datetime.now().isoformat(), qpath),
                    )
            except Exception as exc:
                errors.append(f"Restore failed for {orig}: {exc}")

        manifest["undone_at"] = datetime.now().isoformat()
        manifest["last_undo_restored"] = restored
        manifest["last_undo_errors"] = errors
        try:
            self._save_manifest(manifest_path, manifest)
        except Exception:
            pass
        return {
            "restored_count": restored,
            "already_restored": already,
            "total_entries": total,
            "errors": errors,
            "manifest_path": manifest_path,
        }


DriveSwapOrchestrator = Orchestrator
