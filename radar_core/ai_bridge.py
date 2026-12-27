# -*- coding: utf-8 -*-
"""Two-way online AI brain bridge with hard safety guardrails.

Workflow (no API key required):
1. Export a compact ``DriveRadar_AI_Brief.txt`` bundle (fleet table, ASCII tree
   maps, duplicate clusters, protected assets, risk folders + strict prompt).
2. Paste the brief into any online LLM, then import its ``DriveRadar Plan JSON``
   block back into DriveRadar.
3. Every action is validated against non-negotiable guardrails before it can
   ever reach the execution queue.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from fnmatch import fnmatch
from typing import Any, Dict, List, Optional, Tuple

from . import mapper
from .radar_engine import (
    ALLOWED_CLUSTER_VERIFICATIONS,
    DEFAULT_PROTECTED_EXTS,
    DuplicateCluster,
    IndexedFile,
    RadarEngine,
    RadarFindings,
    format_size,
    norm_path_key,
    format_serial_short,
    sanitize_drive_label,
)

SCHEMA_VERSION = "1.0"
ALLOWED_ACTIONS = {
    "QUARANTINE_DUPLICATES",
    "COPY_BACKUP",
    "MOVE_PROJECT",
    "RESCUE_UNIQUE",
}

FORBIDDEN_DELETE_KEYS = {
    "hard_delete",
    "permanent_delete",
    "delete_files",
    "delete_source",
    "delete_source_folder",
    "force_delete",
    "permanent",
    "no_undo",
    "wipe",
    "erase",
}
FORBIDDEN_VERIFY_BYPASS_KEYS = {
    "skip_verify",
    "skip_verification",
    "bypass_sha256",
    "bypass_verification",
    "no_sha256",
}


class AIPlanError(ValueError):
    """Raised when the imported AI output is not a valid DriveRadar Plan JSON."""


@dataclass
class AIPlan:
    schema_version: str
    summary: str = ""
    advice: List[str] = field(default_factory=list)
    actions: List[Dict[str, Any]] = field(default_factory=list)
    raw_text: str = ""

    def to_dict(self) -> Dict:
        return {
            "schema_version": self.schema_version,
            "summary": self.summary,
            "advice": list(self.advice),
            "actions": list(self.actions),
        }


@dataclass
class RejectedAction:
    index: int
    action_type: str
    reason: str
    rule: str
    action: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "index": self.index,
            "action_type": self.action_type,
            "reason": self.reason,
            "rule": self.rule,
            "action": self.action,
        }


@dataclass
class PlanValidationResult:
    plan: AIPlan
    safe_actions: List[Dict[str, Any]] = field(default_factory=list)
    rejected: List[RejectedAction] = field(default_factory=list)

    @property
    def is_fully_safe(self) -> bool:
        return len(self.rejected) == 0

    @property
    def safe_count(self) -> int:
        return len(self.safe_actions)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected)

    def to_dict(self) -> Dict:
        return {
            "plan": self.plan.to_dict(),
            "safe_actions": self.safe_actions,
            "rejected": [r.to_dict() for r in self.rejected],
            "safe_count": self.safe_count,
            "rejected_count": self.rejected_count,
            "is_fully_safe": self.is_fully_safe,
        }


# ---------------------------------------------------------------------------
# Brief export
# ---------------------------------------------------------------------------

def default_brief_path(app_dir: str) -> str:
    return os.path.join(app_dir, "DriveRadar_AI_Brief.txt")


def _drive_label_for(serial: str, findings: RadarFindings) -> str:
    for d in findings.drives:
        if d.get("volume_serial", "").upper() == serial.upper():
            return d.get("label", "") or serial
    return serial


def build_ai_brief(
    engine: RadarEngine,
    findings: RadarFindings,
    calendar: Optional[str] = None,
    max_tree_lines: int = 400,
) -> str:
    """Build the token-efficient DriveRadar AI Brief text."""
    cal = calendar or engine.catalog.get_setting("calendar", "shamsi") or "shamsi"
    drives = engine.catalog.list_drives()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines: List[str] = []
    lines.append("=" * 72)
    lines.append("DRIVERADAR AI BRIEF  |  schema_version: 1.0")
    lines.append(f"Generated: {now}  |  Calendar: {cal}")
    lines.append("=" * 72)
    lines.append("")
    lines.append("## 1. FLEET CAPACITY TABLE")
    lines.append("| Drive Label | Volume Serial | Total | Used | Free | Files | Last Scan |")
    lines.append("|---|---|---|---|---|---|---|")
    for d in drives:
        used = max(0, int(d.get("total_bytes", 0)) - int(d.get("free_bytes", 0)))
        lines.append(
            "| {label} | {serial} | {total} | {used} | {free} | {files} | {scan} |".format(
                label=d.get("label", "") or "(no label)",
                serial=d.get("volume_serial", ""),
                total=format_size(int(d.get("total_bytes", 0))),
                used=format_size(used),
                free=format_size(int(d.get("free_bytes", 0))),
                files=int(d.get("file_count", 0)),
                scan=(d.get("last_scan_at", "") or "")[:19].replace("T", " "),
            )
        )
    lines.append("")

    lines.append("## 2. ASCII TREE MAPS (all scanned drives)")
    for d in drives:
        serial = d.get("volume_serial", "")
        label = d.get("label", "") or "(no label)"
        lines.append("")
        lines.append(f"### DRIVE: {label}  [serial: {serial}]  root: {d.get('root_path', '')}")
        tree = engine.catalog.get_tree_map(serial, calendar=cal)
        if not tree:
            lines.append("(empty tree map)")
        else:
            tree_lines = tree.splitlines()
            if max_tree_lines and len(tree_lines) > max_tree_lines:
                lines.extend(tree_lines[:max_tree_lines])
                lines.append(f"... ({len(tree_lines) - max_tree_lines} more lines truncated)")
            else:
                lines.extend(tree_lines)
    lines.append("")

    lines.append("## 3. DUPLICATE CLUSTERS (verified exact duplicates)")
    if not findings.clusters:
        lines.append("(none)")
    for c in findings.clusters:
        lines.append("")
        v_method = c.verification_method or c.verification
        hash_part = f"sha256={c.sha256}" if c.sha256 else f"quick_hash={c.quick_hash}"
        lines.append(
            f"### CLUSTER {c.cluster_id} | size={format_size(c.size)} ({c.size} B) | "
            f"{hash_part} | verification_method={v_method} | verified={c.verified} | "
            f"reclaimable={format_size(c.reclaimable_bytes)}"
        )
        lines.append(
            f"MASTER: {c.master.full_path}  [drive={c.master.volume_serial} label={c.master.drive_label}]"
        )
        for cand in c.duplicates:
            flags = []
            if cand.is_collect:
                flags.append("collect")
            if cand.is_protected or not cand.can_quarantine:
                flags.append("PROTECTED_DO_NOT_QUARANTINE")
            lines.append(
                f"DUPLICATE: {cand.file.full_path}  [drive={cand.file.volume_serial} "
                f"label={cand.file.drive_label}] flags={','.join(flags) or 'quarantinable'}"
            )
    if findings.unverified_clusters:
        lines.append("")
        lines.append("### UNVERIFIED CANDIDATES (offer full SHA-256 required, NEVER quarantine)")
        for u in findings.unverified_clusters:
            lines.append(f"- size={format_size(u.size)} quick={u.quick_hash[:12]} files={len(u.files)}")
            for f in u.files:
                lines.append(f"  - {f.full_path} [drive={f.volume_serial}]")
    lines.append("")

    lines.append("## 4. PROTECTED UNIQUE ASSETS INSIDE COLLECT/CLEANUP FOLDERS")
    if not findings.unique_collect_assets:
        lines.append("(none)")
    for a in findings.unique_collect_assets:
        lines.append(
            f"- PROTECTED UNIQUE: {a.file.full_path}  [drive={a.file.volume_serial} "
            f"size={format_size(a.file.size)}]  NEVER QUARANTINE — rescue/backup only"
        )
    lines.append("")

    lines.append("## 5. SUSPECTED TRIMMED CLIPS & CAMERA FILENAME COLLISIONS (READ-ONLY)")
    if not findings.suspected_collisions:
        lines.append("(none)")
    for coll in findings.suspected_collisions:
        lines.append(
            f"- {coll.filename} | category={coll.category} | read_only=true | "
            f"master(larger)={coll.master_file.full_path} [{format_size(coll.master_file.size)}] | "
            f"other={coll.other_file.full_path} [{format_size(coll.other_file.size)}] | "
            f"ratio={coll.size_ratio_pct}%"
        )
    lines.append("")

    lines.append("## 6. SINGLE-COPY HIGH-RISK FOLDERS (zero backup on any other drive)")
    if not findings.single_copy_folders:
        lines.append("(none)")
    for fo in findings.single_copy_folders:
        lines.append(
            f"- {fo.rel_path}  [drive={fo.volume_serial} label={fo.drive_label} "
            f"size={format_size(fo.size)} files={fo.file_count} backup=0%]"
        )
    lines.append("")

    lines.append("=" * 72)
    lines.append("## 7. STRICT SYSTEM PROMPT FOR THE ONLINE AI")
    lines.append("=" * 72)
    lines.extend(strict_prompt_lines())
    return "\n".join(lines) + "\n"


def strict_prompt_lines() -> List[str]:
    """Return the strict, non-negotiable system prompt given to the online AI."""
    return [
            "You are DriveRadar's archival planning assistant for Windows video/media archives.",
            "Read the fleet table, tree maps, duplicate clusters, protected assets and warnings above.",
            "Return TWO things:",
            "  1. Short human-readable advice (markdown/plain text).",
            "  2. ONE fenced JSON code block titled DriveRadar Plan JSON, exactly matching this schema:",
            "",
            "{",
            '  "schema_version": "1.0",',
            '  "summary": "one line plan summary",',
            '  "advice": ["human advice bullet 1", "bullet 2"],',
            '  "actions": [',
            '    {"action": "QUARANTINE_DUPLICATES", "cluster_id": 1, "duplicate_paths": ["<optional subset of duplicate paths>"], "reason": "why"},',
            '    {"action": "COPY_BACKUP", "source_drive": "<volume_serial or label>", "source_path": "<relative or absolute path>", "dest_drive": "<volume_serial or label>", "dest_path": "<destination folder ending with / or file path>", "reason": "why"},',
            '    {"action": "MOVE_PROJECT", "source_drive": "<volume_serial or label>", "source_path": "<relative or absolute path>", "dest_drive": "<volume_serial or label>", "dest_path": "<destination folder or path>", "reason": "why"},',
            '    {"action": "RESCUE_UNIQUE", "source_drive": "<volume_serial or label>", "source_path": "<relative or absolute path>", "dest_drive": "<volume_serial or label>", "dest_path": "<destination folder ending with / or file path>", "reason": "why"}',
            "  ]",
            "}",
            "",
            "NON-NEGOTIABLE SAFETY RULES (violating any rule makes the action rejected):",
            "1. NEVER propose hard deletes, permanent deletes, wipe/erase, or delete_source/delete_source_folder flags. DriveRadar never hard-deletes files.",
            "2. QUARANTINE_DUPLICATES may only reference a cluster_id from section 3 with verified=true (verification_method: full_sha256, quick_hash_large, or quick_hash). Full SHA-256 verification is mandatory for strict mode and cross-drive MOVE_PROJECT transfers.",
            "3. NEVER quarantine a master copy, an unverified candidate, or any unique asset inside Collect/Cleanup folders. Only exact duplicate candidates may be quarantined, and they are moved to _DRIVERADAR_QUARANTINE_<timestamp> with an undo manifest (never deleted).",
            "4. NEVER overwrite a larger/longer master or camera collision media file with a smaller trimmed clip. Suspected trims/collisions are READ-ONLY warnings.",
            "5. For MOVE_PROJECT, DriveRadar copies first, verifies full SHA-256 of every copied file, and only then quarantines the source files (never hard-deletes the source folder). Do not set skip_verify/bypass_sha256 or overwrite flags.",
            "6. RESCUE_UNIQUE may only target files listed in section 4; it copies them to safety and leaves the source untouched.",
            "7. Prefer batching operations per drive so the user minimizes drive swaps. Keep the plan compact and token-efficient.",
            "8. Use only the 4 allowed action names: QUARANTINE_DUPLICATES, COPY_BACKUP, MOVE_PROJECT, RESCUE_UNIQUE.",
            "",
            "Return the human advice first, then the DriveRadar Plan JSON code block.",
        ]


def export_ai_brief(
    engine: RadarEngine,
    findings: RadarFindings,
    output_path: Optional[str] = None,
    calendar: Optional[str] = None,
    max_tree_lines: int = 400,
) -> Dict[str, Any]:
    out = output_path or default_brief_path(engine.app_dir)
    out = os.path.abspath(out)
    parent = os.path.dirname(out)
    if parent:
        os.makedirs(parent, exist_ok=True)
    text = build_ai_brief(engine, findings, calendar=calendar, max_tree_lines=max_tree_lines)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return {"path": out, "content": text, "bytes": len(text.encode("utf-8"))}


# ---------------------------------------------------------------------------
# Multi-file report bundles (Summary vs Detailed)
# ---------------------------------------------------------------------------

SUMMARY_MAJOR_CLUSTER_MIN_BYTES = 100 * 1024 * 1024  # 100 MB
SUMMARY_TOP_CLUSTERS = 200
SUMMARY_TOP_COLLISIONS = 30
SUMMARY_TREE_MAX_DEPTH = 3
BRIEF_PREVIEW_MAX_BYTES = 120 * 1024  # 120 KB preview cap for the browser UI
SUMMARY_MAX_DUPS_PER_CLUSTER = 50


def _top_folder(rel_path: str) -> str:
    rel = (rel_path or "").replace("\\", "/").strip("/")
    if "/" in rel:
        return rel.split("/", 1)[0]
    return "(root)"


def _serial_short_safe(serial: str) -> str:
    cleaned = "".join(ch for ch in (serial or "").upper() if ch.isalnum())
    return cleaned[:8] or "SERIAL"


def drive_file_stem(label: str, serial: str) -> str:
    """Return ``Drive_<SafeLabel>_<SerialShort>`` used for per-drive report files."""
    safe = sanitize_drive_label(label or "", serial)
    return f"Drive_{safe}_{_serial_short_safe(serial)}"


def _drive_label(drive: Dict[str, Any]) -> str:
    serial = str(drive.get("volume_serial", "") or "").upper()
    label = (drive.get("label") or "").strip()
    return label or serial or "(no label)"


def _capacity_lines(drives: List[Dict[str, Any]]) -> List[str]:
    lines = [
        "| Drive Label | Volume Serial | Total | Used | Free | Files | Last Scan |",
        "|---|---|---|---|---|---|---|",
    ]
    for d in drives:
        used = max(0, int(d.get("total_bytes", 0)) - int(d.get("free_bytes", 0)))
        lines.append(
            "| {label} | {serial} | {total} | {used} | {free} | {files} | {scan} |".format(
                label=_drive_label(d),
                serial=d.get("volume_serial", ""),
                total=format_size(int(d.get("total_bytes", 0))),
                used=format_size(used),
                free=format_size(int(d.get("free_bytes", 0))),
                files=int(d.get("file_count", 0)),
                scan=(d.get("last_scan_at", "") or "")[:19].replace("T", " "),
            )
        )
    return lines


def compute_folder_duplicate_rollup(findings: RadarFindings) -> List[Dict[str, Any]]:
    """Aggregate verified duplicate files by (master drive/top folder) <-> (dup drive/top folder)."""
    groups: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for c in findings.clusters:
        if not c.verified:
            continue
        m = c.master
        m_serial = str(m.volume_serial or "").upper()
        m_label = (m.drive_label or m_serial or "(no label)").strip()
        m_top = _top_folder(m.rel_path)
        for cand in c.duplicates:
            f = cand.file
            d_serial = str(f.volume_serial or "").upper()
            d_label = (f.drive_label or d_serial or "(no label)").strip()
            d_top = _top_folder(f.rel_path)
            key = (m_serial, m_top, d_serial, d_top)
            g = groups.get(key)
            if g is None:
                g = {
                    "master_drive": m_label,
                    "master_serial": m_serial,
                    "master_top_folder": m_top,
                    "dup_drive": d_label,
                    "dup_serial": d_serial,
                    "dup_top_folder": d_top,
                    "duplicate_file_count": 0,
                    "reclaimable_bytes": 0,
                    "samples": [],
                }
                groups[key] = g
            g["duplicate_file_count"] += 1
            if cand.can_quarantine:
                g["reclaimable_bytes"] += int(f.size or 0)
            if len(g["samples"]) < 3:
                name = f.name or os.path.basename(f.rel_path or "")
                if name and name not in g["samples"]:
                    g["samples"].append(name)
    rows = list(groups.values())
    rows.sort(
        key=lambda r: (
            -int(r["reclaimable_bytes"]),
            -int(r["duplicate_file_count"]),
            r["master_drive"].lower(),
            r["master_top_folder"].lower(),
        )
    )
    return rows


def _rollup_matrix_lines(rows: List[Dict[str, Any]]) -> List[str]:
    lines = [
        "| Master Drive | Master Top Folder | Duplicate Drive | Duplicate Top Folder | Files | Reclaimable | Sample Filenames |",
        "|---|---|---|---|---|---|---|",
    ]
    if not rows:
        lines.append("| (none) | - | - | - | 0 | 0 B | - |")
        return lines
    for r in rows:
        lines.append(
            "| {md} | {mf} | {dd} | {df} | {cnt} | {rec} | {samples} |".format(
                md=r["master_drive"],
                mf=r["master_top_folder"],
                dd=r["dup_drive"],
                df=r["dup_top_folder"],
                cnt=int(r["duplicate_file_count"]),
                rec=format_size(int(r["reclaimable_bytes"])),
                samples=", ".join(r.get("samples") or []) or "-",
            )
        )
    return lines


def _cluster_block_lines(c: DuplicateCluster, max_dups: Optional[int] = None) -> List[str]:
    lines: List[str] = []
    v_method = c.verification_method or c.verification
    hash_part = f"sha256={c.sha256}" if c.sha256 else f"quick_hash={c.quick_hash}"
    lines.append(
        f"### CLUSTER {c.cluster_id} | size={format_size(c.size)} ({c.size} B) | "
        f"{hash_part} | verification_method={v_method} | verified={c.verified} | "
        f"reclaimable={format_size(c.reclaimable_bytes)}"
    )
    lines.append(
        f"MASTER: {c.master.full_path}  [drive={c.master.volume_serial} label={c.master.drive_label}]"
    )
    dups = c.duplicates
    shown = dups if max_dups is None else dups[:max_dups]
    for cand in shown:
        flags = []
        if cand.is_collect:
            flags.append("collect")
        if cand.is_protected or not cand.can_quarantine:
            flags.append("PROTECTED_DO_NOT_QUARANTINE")
        lines.append(
            f"DUPLICATE: {cand.file.full_path}  [drive={cand.file.volume_serial} "
            f"label={cand.file.drive_label}] flags={','.join(flags) or 'quarantinable'}"
        )
    if max_dups is not None and len(dups) > max_dups:
        lines.append(f"... ({len(dups) - max_dups} more duplicate file(s) in this cluster; see detailed archive mode)")
    return lines


def _collect_summary_lines(findings: RadarFindings) -> List[str]:
    if not findings.unique_collect_assets:
        return ["(none)"]
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for a in findings.unique_collect_assets:
        key = (str(a.file.volume_serial or "").upper(), a.folder or "(root)")
        g = groups.setdefault(key, {"count": 0, "bytes": 0, "samples": [], "label": a.file.drive_label})
        g["count"] += 1
        g["bytes"] += int(a.file.size or 0)
        if len(g["samples"]) < 3 and a.file.name not in g["samples"]:
            g["samples"].append(a.file.name)
    rows = sorted(groups.items(), key=lambda kv: (-kv[1]["bytes"], kv[0]))
    lines: List[str] = []
    for (serial, folder), g in rows:
        label = g.get("label") or serial
        lines.append(
            f"- {label} [{serial}] :: {folder} — {g['count']} protected file(s), "
            f"{format_size(g['bytes'])} (NEVER QUARANTINE; samples: {', '.join(g['samples']) or '-'})"
        )
    return lines


def _single_copy_lines(findings: RadarFindings) -> List[str]:
    if not findings.single_copy_folders:
        return ["(none)"]
    lines: List[str] = []
    for fo in findings.single_copy_folders:
        lines.append(
            f"- {fo.rel_path}  [drive={fo.volume_serial} label={fo.drive_label} "
            f"size={format_size(fo.size)} files={fo.file_count} backup=0%]"
        )
    return lines


def _collision_line(coll: Any) -> str:
    return (
        f"- {coll.filename} | category={coll.category} | read_only=true | "
        f"master(larger)={coll.master_file.full_path} [{format_size(coll.master_file.size)}] | "
        f"other={coll.other_file.full_path} [{format_size(coll.other_file.size)}] | "
        f"ratio={coll.size_ratio_pct}%"
    )


def _default_drive_index(drives: List[Dict[str, Any]], suffix: str, prefix: str = "") -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for d in drives:
        serial = str(d.get("volume_serial", "") or "").upper()
        label = _drive_label(d)
        name = f"{prefix}{drive_file_stem(label, serial)}_{suffix}.txt"
        out.append({"name": name, "drive_label": label, "volume_serial": serial, "size_fmt": ""})
    return out


def _drive_index_lines(index: List[Dict[str, Any]]) -> List[str]:
    if not index:
        return ["(no per-drive files)"]
    lines: List[str] = []
    for item in index:
        size_part = f" ({item['size_fmt']})" if item.get("size_fmt") else ""
        serial_part = f" [{item.get('volume_serial', '')}]" if item.get("volume_serial") else ""
        lines.append(f"- {item['name']} — {item.get('drive_label', '')}{serial_part}{size_part}")
    return lines


def _drive_tree_summary(engine: RadarEngine, serial: str, calendar: str, max_depth: int = SUMMARY_TREE_MAX_DEPTH) -> str:
    folders = engine.catalog.get_folders(serial)
    if folders:
        try:
            root = mapper.tree_from_folder_records(folders)
            if root is not None and root.children:
                return mapper.render_summary_tree(root, calendar=calendar, max_depth=max_depth)
        except Exception:
            pass
    tree_map = engine.catalog.get_tree_map(serial, calendar=calendar)
    if not tree_map:
        return ""
    return mapper.render_summary_tree(tree_map, calendar=calendar, max_depth=max_depth)


def _drive_full_tree(engine: RadarEngine, serial: str, calendar: str) -> str:
    """Return the 100% untruncated ASCII tree map for one drive."""
    folders = engine.catalog.get_folders(serial)
    if folders:
        try:
            root = mapper.tree_from_folder_records(folders)
            if root is not None and root.children:
                rendered = mapper.render_tree(root, calendar=calendar)
                if rendered:
                    return rendered
        except Exception:
            pass
    return engine.catalog.get_tree_map(serial, calendar=calendar) or ""


def build_summary_fleet_brief(
    engine: RadarEngine,
    findings: RadarFindings,
    calendar: Optional[str] = None,
    drive_file_index: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Build the compact ``00_Fleet_Summary_AI_Brief.txt`` (LLM-friendly)."""
    cal = calendar or engine.catalog.get_setting("calendar", "shamsi") or "shamsi"
    drives = engine.catalog.list_drives()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if drive_file_index is None:
        drive_file_index = _default_drive_index(drives, "Summary")

    lines: List[str] = []
    lines.append("=" * 72)
    lines.append("DRIVERADAR AI BRIEF — SUMMARY MODE  |  schema_version: 1.0")
    lines.append(f"Generated: {now}  |  Calendar: {cal}  |  Mode: summary (LLM-friendly)")
    lines.append("=" * 72)
    lines.append("")

    lines.append("## 1. FLEET CAPACITY TABLE")
    lines.extend(_capacity_lines(drives))
    lines.append("")

    lines.append("## 2. FOLDER-LEVEL DUPLICATE ROLLUP MATRIX")
    lines.append("Verified duplicate files grouped by master/duplicate drive + top-level folder (sorted by reclaimable size).")
    lines.extend(_rollup_matrix_lines(compute_folder_duplicate_rollup(findings)))
    lines.append("")

    lines.append("## 3. HIGH-IMPACT INDIVIDUAL CLUSTERS (>= 100 MB, top 200)")
    verified = [c for c in findings.clusters if c.verified]
    major = sorted(
        [c for c in verified if int(c.size) >= SUMMARY_MAJOR_CLUSTER_MIN_BYTES],
        key=lambda c: (-c.reclaimable_bytes, -c.size, c.cluster_id),
    )
    top_clusters = major[:SUMMARY_TOP_CLUSTERS]
    if not top_clusters:
        lines.append("(no verified clusters >= 100 MB)")
    for c in top_clusters:
        lines.append("")
        lines.extend(_cluster_block_lines(c, max_dups=SUMMARY_MAX_DUPS_PER_CLUSTER))
    remaining = major[SUMMARY_TOP_CLUSTERS:] + [
        c for c in verified if int(c.size) < SUMMARY_MAJOR_CLUSTER_MIN_BYTES
    ]
    if remaining:
        rem_bytes = sum(c.reclaimable_bytes for c in remaining)
        lines.append("")
        lines.append(
            f"... {len(remaining)} smaller/remaining verified cluster(s) (< 100 MB or beyond top "
            f"{SUMMARY_TOP_CLUSTERS}) summarized: reclaimable={format_size(rem_bytes)}. "
            "See detailed archive mode for every individual record."
        )
    lines.append("")

    lines.append("## 4. SINGLE-COPY HIGH-RISK FOLDERS (zero backup on any other drive)")
    lines.extend(_single_copy_lines(findings))
    lines.append("")

    lines.append("## 5. PROTECTED COLLECT ASSETS (summary by folder)")
    lines.extend(_collect_summary_lines(findings))
    lines.append("")

    lines.append("## 6. SUSPECTED TRIMMED CLIPS & CAMERA COLLISIONS (top 30 largest, READ-ONLY)")
    if not findings.suspected_collisions:
        lines.append("(none)")
    else:
        for coll in findings.suspected_collisions[:SUMMARY_TOP_COLLISIONS]:
            lines.append(_collision_line(coll))
        if len(findings.suspected_collisions) > SUMMARY_TOP_COLLISIONS:
            lines.append(
                f"... ({len(findings.suspected_collisions) - SUMMARY_TOP_COLLISIONS} more collision(s) omitted; "
                "see detailed archive mode)"
            )
    lines.append("")

    lines.append("## 7. PER-DRIVE SUMMARY FILES INDEX (each drive has its own .txt file)")
    lines.extend(_drive_index_lines(drive_file_index))
    lines.append("")

    lines.append("=" * 72)
    lines.append("## 8. STRICT SYSTEM PROMPT FOR THE ONLINE AI")
    lines.append("=" * 72)
    lines.extend(strict_prompt_lines())
    return "\n".join(lines) + "\n"


def build_drive_summary_brief(
    engine: RadarEngine,
    findings: RadarFindings,
    drive: Dict[str, Any],
    calendar: Optional[str] = None,
) -> str:
    """Build one ``Drive_<SafeLabel>_<SerialShort>_Summary.txt`` file."""
    cal = calendar or engine.catalog.get_setting("calendar", "shamsi") or "shamsi"
    serial = str(drive.get("volume_serial", "") or "").upper()
    label = _drive_label(drive)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: List[str] = []
    lines.append("=" * 72)
    lines.append(f"DRIVERADAR DRIVE SUMMARY — {label}  [{serial}]")
    lines.append(f"Generated: {now}  |  Calendar: {cal}  |  Depth: {SUMMARY_TREE_MAX_DEPTH}")
    lines.append("=" * 72)
    used = max(0, int(drive.get("total_bytes", 0)) - int(drive.get("free_bytes", 0)))
    lines.append(
        f"Capacity: total={format_size(int(drive.get('total_bytes', 0)))} "
        f"used={format_size(used)} free={format_size(int(drive.get('free_bytes', 0)))} "
        f"files={int(drive.get('file_count', 0))} root={drive.get('root_path', '')}"
    )
    lines.append("")

    lines.append("## 1. SMART PROJECT TREE (depth 3, breadth-first, noisy/empty collapsed)")
    tree_text = _drive_tree_summary(engine, serial, cal, SUMMARY_TREE_MAX_DEPTH)
    lines.append(tree_text if tree_text else "(empty tree map)")
    lines.append("")

    lines.append("## 2. DRIVE DUPLICATE SUMMARY")
    drive_clusters: List[Tuple[DuplicateCluster, int, int]] = []
    for c in findings.clusters:
        if not c.verified:
            continue
        dups_here = [d for d in c.duplicates if str(d.file.volume_serial or "").upper() == serial]
        master_here = str(c.master.volume_serial or "").upper() == serial
        if master_here or dups_here:
            reclaim_here = sum(int(d.file.size or 0) for d in dups_here if d.can_quarantine)
            drive_clusters.append((c, len(dups_here), reclaim_here))
    if not drive_clusters:
        lines.append("(no verified duplicate clusters involving this drive)")
    else:
        total_dup_files = sum(n for _, n, _ in drive_clusters)
        total_reclaim = sum(r for _, _, r in drive_clusters)
        lines.append(
            f"Involved in {len(drive_clusters)} verified cluster(s); duplicate files on this drive: "
            f"{total_dup_files}; reclaimable here: {format_size(total_reclaim)}."
        )
        drive_clusters.sort(key=lambda t: (-t[2], -t[0].size, t[0].cluster_id))
        for c, n_here, reclaim_here in drive_clusters[:25]:
            lines.append(
                f"- CLUSTER {c.cluster_id} | size={format_size(c.size)} | duplicates_on_this_drive={n_here} | "
                f"reclaimable_here={format_size(reclaim_here)} | master={c.master.rel_path} "
                f"[{c.master.volume_serial}]"
            )
        if len(drive_clusters) > 25:
            lines.append(f"... ({len(drive_clusters) - 25} more cluster(s) involving this drive)")
    lines.append("")

    lines.append("## 3. PROTECTED COLLECT ASSETS ON THIS DRIVE")
    assets = [a for a in findings.unique_collect_assets if str(a.file.volume_serial or "").upper() == serial]
    if not assets:
        lines.append("(none)")
    else:
        by_folder: Dict[str, List[Any]] = {}
        for a in assets:
            by_folder.setdefault(a.folder or "(root)", []).append(a)
        for folder, items in sorted(by_folder.items(), key=lambda kv: -sum(x.file.size for x in kv[1])):
            total = sum(int(x.file.size or 0) for x in items)
            lines.append(f"- {folder}: {len(items)} protected file(s), {format_size(total)} (NEVER QUARANTINE)")
    lines.append("")

    lines.append("## 4. SINGLE-COPY HIGH-RISK FOLDERS ON THIS DRIVE")
    scoped = [fo for fo in findings.single_copy_folders if str(fo.volume_serial or "").upper() == serial]
    if not scoped:
        lines.append("(none)")
    else:
        for fo in scoped:
            lines.append(
                f"- {fo.rel_path} — {format_size(fo.size)}, {fo.file_count} files, backup=0%"
            )
    lines.append("")

    lines.append("## 5. TRIM / CAMERA COLLISIONS INVOLVING THIS DRIVE")
    colls = [
        c for c in findings.suspected_collisions
        if str(c.master_file.volume_serial or "").upper() == serial
        or str(c.other_file.volume_serial or "").upper() == serial
    ]
    if not colls:
        lines.append("(none)")
    else:
        for coll in colls[:15]:
            lines.append(_collision_line(coll))
        if len(colls) > 15:
            lines.append(f"... ({len(colls) - 15} more collision(s) involving this drive)")
    return "\n".join(lines) + "\n"


def build_detailed_overview(
    engine: RadarEngine,
    findings: RadarFindings,
    calendar: Optional[str] = None,
    detailed_index: Optional[List[Dict[str, Any]]] = None,
) -> str:
    cal = calendar or engine.catalog.get_setting("calendar", "shamsi") or "shamsi"
    drives = engine.catalog.list_drives()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: List[str] = []
    lines.append("=" * 72)
    lines.append("DRIVERADAR AI BRIEF — DETAILED ARCHIVE OVERVIEW  |  schema_version: 1.0")
    lines.append(f"Generated: {now}  |  Calendar: {cal}  |  Mode: detailed (zero silent truncation)")
    lines.append("=" * 72)
    lines.append("")

    lines.append("## 1. FLEET CAPACITY TABLE")
    lines.extend(_capacity_lines(drives))
    lines.append("")

    lines.append("## 2. FOLDER-LEVEL DUPLICATE ROLLUP MATRIX")
    lines.extend(_rollup_matrix_lines(compute_folder_duplicate_rollup(findings)))
    lines.append("")

    lines.append("## 3. PROTECTED UNIQUE ASSETS INSIDE COLLECT/CLEANUP FOLDERS")
    if not findings.unique_collect_assets:
        lines.append("(none)")
    for a in findings.unique_collect_assets:
        lines.append(
            f"- PROTECTED UNIQUE: {a.file.full_path}  [drive={a.file.volume_serial} "
            f"size={format_size(a.file.size)}]  NEVER QUARANTINE — rescue/backup only"
        )
    lines.append("")

    lines.append("## 4. SINGLE-COPY HIGH-RISK FOLDERS (zero backup on any other drive)")
    lines.extend(_single_copy_lines(findings))
    lines.append("")

    lines.append("## 5. BUNDLE FILE INDEX")
    if detailed_index:
        lines.extend(_drive_index_lines(detailed_index))
    else:
        lines.append("- 01_Duplicates_Major_100MB_Plus.txt")
        lines.append("- 02_Duplicates_Under_100MB.txt")
        lines.append("- 03_Trim_Collisions_Full.txt")
        lines.append("- Drives/Drive_<SafeLabel>_<SerialShort>_Full_Tree.txt (one per drive)")
    lines.append("")

    lines.append("=" * 72)
    lines.append("## 6. STRICT SYSTEM PROMPT FOR THE ONLINE AI")
    lines.append("=" * 72)
    lines.extend(strict_prompt_lines())
    return "\n".join(lines) + "\n"


def build_duplicates_section(
    findings: RadarFindings,
    title: str,
    min_bytes: Optional[int] = None,
    max_bytes: Optional[int] = None,
) -> str:
    lines: List[str] = []
    lines.append("=" * 72)
    lines.append(title)
    lines.append("=" * 72)
    lines.append("")
    selected: List[DuplicateCluster] = []
    for c in findings.clusters:
        if not c.verified:
            continue
        size = int(c.size)
        if min_bytes is not None and size < min_bytes:
            continue
        if max_bytes is not None and size >= max_bytes:
            continue
        selected.append(c)
    selected.sort(key=lambda c: (-c.size, -c.reclaimable_bytes, c.cluster_id))
    if not selected:
        lines.append("(none)")
    for c in selected:
        lines.append("")
        lines.extend(_cluster_block_lines(c))
    return "\n".join(lines) + "\n"


def build_collisions_section(findings: RadarFindings) -> str:
    lines: List[str] = []
    lines.append("=" * 72)
    lines.append("SUSPECTED TRIMMED CLIPS & CAMERA FILENAME COLLISIONS (READ-ONLY, FULL LIST)")
    lines.append("=" * 72)
    lines.append("")
    if not findings.suspected_collisions:
        lines.append("(none)")
    for coll in findings.suspected_collisions:
        lines.append(_collision_line(coll))
    return "\n".join(lines) + "\n"


def _write_text(path: str, text: str) -> int:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return len(text.encode("utf-8"))


def _bundle_file_entry(path: str, bundle_dir: str, drive_label: str = "Fleet", drive_serial: str = "") -> Dict[str, Any]:
    size_bytes = os.path.getsize(path)
    return {
        "name": os.path.relpath(path, bundle_dir).replace("\\", "/"),
        "path": path,
        "size_bytes": int(size_bytes),
        "size_fmt": format_size(size_bytes),
        "drive_label": drive_label,
        "volume_serial": drive_serial,
    }


def export_brief_bundle(
    engine: RadarEngine,
    findings: RadarFindings,
    mode: str = "summary",
    output_dir: Optional[str] = None,
    app_dir: Optional[str] = None,
    calendar: Optional[str] = None,
) -> Dict[str, Any]:
    """Export the per-drive multi-file report bundle in ``summary`` or ``detailed`` mode."""
    mode = (mode or "summary").strip().lower()
    if mode not in ("summary", "detailed"):
        raise ValueError(f"Unsupported report mode: {mode}")
    cal = calendar or engine.catalog.get_setting("calendar", "shamsi") or "shamsi"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_dir = (
        os.path.abspath(output_dir)
        if output_dir
        else os.path.join(os.path.abspath(app_dir or engine.app_dir), "reports")
    )
    folder_name = (
        f"DriveRadar_Summary_{stamp}" if mode == "summary" else f"DriveRadar_Detailed_{stamp}"
    )
    bundle_dir = os.path.join(base_dir, folder_name)
    os.makedirs(bundle_dir, exist_ok=True)
    drives = engine.catalog.list_drives()

    files: List[Dict[str, Any]] = []
    main_name = (
        "00_Fleet_Summary_AI_Brief.txt"
        if mode == "summary"
        else "00_Fleet_Overview_and_Prompt.txt"
    )
    main_path = os.path.join(bundle_dir, main_name)

    if mode == "summary":
        drive_entries: List[Dict[str, Any]] = []
        for d in drives:
            serial = str(d.get("volume_serial", "") or "").upper()
            label = _drive_label(d)
            content = build_drive_summary_brief(engine, findings, d, calendar=cal)
            fname = f"{drive_file_stem(label, serial)}_Summary.txt"
            fpath = os.path.join(bundle_dir, fname)
            _write_text(fpath, content)
            entry = _bundle_file_entry(fpath, bundle_dir, drive_label=label, drive_serial=serial)
            drive_entries.append(entry)
        index = [
            {
                "name": e["name"],
                "drive_label": e["drive_label"],
                "volume_serial": e["volume_serial"],
                "size_fmt": e["size_fmt"],
            }
            for e in drive_entries
        ]
        main_content = build_summary_fleet_brief(
            engine, findings, calendar=cal, drive_file_index=index
        )
        _write_text(main_path, main_content)
        files.append(_bundle_file_entry(main_path, bundle_dir))
        files.extend(drive_entries)
    else:
        major_text = build_duplicates_section(
            findings,
            "VERIFIED DUPLICATE CLUSTERS — MAJOR (>= 100 MB)",
            min_bytes=SUMMARY_MAJOR_CLUSTER_MIN_BYTES,
        )
        small_text = build_duplicates_section(
            findings,
            "VERIFIED DUPLICATE CLUSTERS — UNDER 100 MB",
            max_bytes=SUMMARY_MAJOR_CLUSTER_MIN_BYTES,
        )
        coll_text = build_collisions_section(findings)
        p01 = os.path.join(bundle_dir, "01_Duplicates_Major_100MB_Plus.txt")
        p02 = os.path.join(bundle_dir, "02_Duplicates_Under_100MB.txt")
        p03 = os.path.join(bundle_dir, "03_Trim_Collisions_Full.txt")
        _write_text(p01, major_text)
        _write_text(p02, small_text)
        _write_text(p03, coll_text)

        drives_dir = os.path.join(bundle_dir, "Drives")
        drive_entries = []
        for d in drives:
            serial = str(d.get("volume_serial", "") or "").upper()
            label = _drive_label(d)
            full_tree = _drive_full_tree(engine, serial, cal)
            header = [
                "=" * 72,
                f"DRIVERADAR FULL TREE MAP — {label}  [{serial}]",
                f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  Calendar: {cal}",
                "100% UNTRUNCATED — every folder recorded by DriveRadar.",
                "=" * 72,
                "",
            ]
            content = "\n".join(header) + (full_tree if full_tree else "(empty tree map)") + "\n"
            fname = f"{drive_file_stem(label, serial)}_Full_Tree.txt"
            fpath = os.path.join(drives_dir, fname)
            _write_text(fpath, content)
            entry = _bundle_file_entry(fpath, bundle_dir, drive_label=label, drive_serial=serial)
            drive_entries.append(entry)

        index = [
            {
                "name": e["name"],
                "drive_label": e["drive_label"],
                "volume_serial": e["volume_serial"],
                "size_fmt": e["size_fmt"],
            }
            for e in drive_entries
        ]
        overview = build_detailed_overview(engine, findings, calendar=cal, detailed_index=index)
        _write_text(main_path, overview)

        files.append(_bundle_file_entry(main_path, bundle_dir))
        files.append(_bundle_file_entry(p01, bundle_dir))
        files.append(_bundle_file_entry(p02, bundle_dir))
        files.append(_bundle_file_entry(p03, bundle_dir))
        files.extend(drive_entries)

    total_bytes = sum(int(f["size_bytes"]) for f in files)
    main_content = ""
    try:
        with open(main_path, "r", encoding="utf-8", errors="replace") as fh:
            main_content = fh.read()
    except OSError:
        main_content = ""
    preview = main_content.encode("utf-8")[:BRIEF_PREVIEW_MAX_BYTES].decode("utf-8", errors="ignore")
    return {
        "mode": mode,
        "output_dir": bundle_dir,
        "main_file": main_path,
        "files": files,
        "total_bytes": int(total_bytes),
        "total_size_fmt": format_size(total_bytes),
        "preview": preview,
    }


# ---------------------------------------------------------------------------
# Plan parsing
# ---------------------------------------------------------------------------

def _balanced_json_candidates(text: str) -> List[str]:
    candidates: List[str] = []
    in_string = False
    escape = False
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    candidates.append(text[start : i + 1])
                    start = -1
    return candidates


def extract_plan_dict(text: str) -> Dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        raise AIPlanError("Empty AI plan input.")

    # 1. Direct JSON object.
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    # 2. Fenced code blocks (prefer json tag / schema_version).
    fenced = re.findall(r"```(?:json|JSON)?\s*(.*?)```", raw, flags=re.DOTALL)
    best: Optional[Dict[str, Any]] = None
    for block in fenced:
        try:
            obj = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            if "schema_version" in obj or "actions" in obj:
                return obj
            if best is None:
                best = obj

    # 3. Balanced brace scanning anywhere in prose.
    for candidate in _balanced_json_candidates(raw):
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and ("schema_version" in obj or "actions" in obj):
            return obj
        if best is None and isinstance(obj, dict):
            best = obj

    if best is not None:
        return best
    raise AIPlanError("No valid DriveRadar Plan JSON block found in AI output.")


def parse_ai_plan(text_or_dict: Any) -> AIPlan:
    if isinstance(text_or_dict, dict):
        data = text_or_dict
        raw_text = json.dumps(text_or_dict, ensure_ascii=False)
    elif isinstance(text_or_dict, str):
        raw_text = text_or_dict
        data = extract_plan_dict(text_or_dict)
    else:
        raise AIPlanError("AI plan must be a JSON string, text containing JSON, or a dict.")

    schema_version = str(data.get("schema_version", "")).strip()
    if schema_version != SCHEMA_VERSION:
        raise AIPlanError(
            f"Unsupported or missing schema_version '{schema_version}'. Expected '{SCHEMA_VERSION}'."
        )

    raw_actions = data.get("actions", [])
    if not isinstance(raw_actions, list):
        raise AIPlanError("'actions' must be a list.")
    actions: List[Dict[str, Any]] = []
    for i, act in enumerate(raw_actions):
        if not isinstance(act, dict):
            raise AIPlanError(f"Action #{i} is not an object.")
        actions.append(dict(act))

    raw_advice = data.get("advice", [])
    if isinstance(raw_advice, str):
        advice = [raw_advice]
    elif isinstance(raw_advice, list):
        advice = [str(x) for x in raw_advice]
    else:
        advice = []

    return AIPlan(
        schema_version=schema_version,
        summary=str(data.get("summary", "") or ""),
        advice=advice,
        actions=actions,
        raw_text=raw_text,
    )


# ---------------------------------------------------------------------------
# Guardrail validation
# ---------------------------------------------------------------------------

class _PlanValidator:
    def __init__(self, engine: RadarEngine, findings: RadarFindings):
        self.engine = engine
        self.findings = findings
        self.drives = engine.catalog.list_drives()
        self.drives_by_serial: Dict[str, Dict] = {
            d["volume_serial"].upper(): d for d in self.drives
        }
        self.alias_to_serials: Dict[str, set] = {}
        for d in self.drives:
            serial = d["volume_serial"].upper()
            self.alias_to_serials.setdefault(serial, set()).add(serial)
            label = (d.get("label") or "").strip().lower()
            if label:
                self.alias_to_serials.setdefault(label, set()).add(serial)
            root_path = (d.get("root_path") or "").strip()
            if root_path:
                self.alias_to_serials.setdefault(root_path.lower(), set()).add(serial)
            mount_point = (d.get("mount_point") or "").strip()
            if mount_point:
                self.alias_to_serials.setdefault(mount_point.lower(), set()).add(serial)

        self.files = engine.catalog.get_files()
        self.file_by_full: Dict[str, IndexedFile] = {}
        self.file_by_serial_rel: Dict[Tuple[str, str], IndexedFile] = {}
        for f in self.files:
            self.file_by_full[norm_path_key(f.full_path)] = f
            self.file_by_serial_rel[(f.volume_serial.upper(), f.rel_path.lower())] = f
        self.folder_by_serial_rel = {
            (fo["volume_serial"].upper(), fo["rel_path"].lower()): fo
            for fo in engine.catalog.get_folders()
        }
        self.unique_asset_by_keys: Dict[str, Any] = {}
        for a in findings.unique_collect_assets:
            self.unique_asset_by_keys[norm_path_key(a.file.full_path)] = a
            self.unique_asset_by_keys[norm_path_key(a.file.rel_path)] = a
            self.unique_asset_by_keys[f"{a.file.volume_serial.upper()}::{a.file.rel_path.lower()}"] = a

    def resolve_drive(self, ref: Any) -> Optional[str]:
        if ref is None:
            return None
        s = str(ref).strip()
        if not s:
            return None
        up = s.upper()
        if up in self.drives_by_serial:
            return up
        matches = self.alias_to_serials.get(s.lower()) or self.alias_to_serials.get(s)
        if not matches:
            return None
        if len(matches) == 1:
            return next(iter(matches))
        # Ambiguous label: do not guess.
        return None

    def drive_root(self, serial: str) -> str:
        d = self.drives_by_serial.get(serial.upper(), {})
        return d.get("root_path") or d.get("mount_point") or ""

    def infer_drive(self, abs_path: str) -> Optional[str]:
        f = self.file_by_full.get(norm_path_key(abs_path))
        if f:
            return f.volume_serial.upper()
        norm_abs = norm_path_key(abs_path)
        best: Optional[Tuple[int, str]] = None
        for d in self.drives:
            for root in (d.get("root_path"), d.get("mount_point")):
                if not root:
                    continue
                nr = norm_path_key(root).rstrip("\\/")
                if norm_abs == nr or norm_abs.startswith(nr + os.sep) or norm_abs.startswith(nr + "/"):
                    if best is None or len(nr) > best[0]:
                        best = (len(nr), d["volume_serial"].upper())
        return best[1] if best else None

    def _rel_from_abs(self, serial: str, abs_path: str) -> Optional[str]:
        f = self.file_by_full.get(norm_path_key(abs_path))
        if f and f.volume_serial.upper() == serial:
            return f.rel_path
        root = self.drive_root(serial)
        if not root:
            return None
        try:
            rel = os.path.relpath(os.path.abspath(abs_path), os.path.abspath(root))
        except ValueError:
            return None
        if rel == ".":
            return ""
        if rel.startswith(".."):
            return None
        return rel.replace("\\", "/").strip("/")

    def _looks_absolute(self, p: str) -> bool:
        return (
            os.path.isabs(p)
            or bool(re.match(r"^[A-Za-z]:[\\/]", p))
            or p.startswith("\\\\")
            or p.startswith("//")
        )

    def resolve_position(
        self, action: Dict[str, Any], path_key: str, drive_key: str
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[str, str]]]:
        raw_path = action.get(path_key)
        if raw_path is None or str(raw_path).strip() == "":
            return None, ("invalid_action", f"Missing required field '{path_key}'.")
        raw_path = str(raw_path).strip()
        raw_drive = action.get(drive_key)

        serial: Optional[str] = None
        rel: Optional[str] = None
        cat_file: Optional[IndexedFile] = None

        if self._looks_absolute(raw_path):
            cat_file = self.file_by_full.get(norm_path_key(raw_path))
            if cat_file is not None:
                serial = cat_file.volume_serial.upper()
                rel = cat_file.rel_path
                if raw_drive is not None:
                    explicit = self.resolve_drive(raw_drive)
                    if explicit and explicit != serial:
                        return None, (
                            "drive_mismatch",
                            f"{drive_key} '{raw_drive}' does not match the drive of {raw_path}.",
                        )
            if serial is None and raw_drive is not None:
                serial = self.resolve_drive(raw_drive)
                if serial is None:
                    return None, ("unknown_drive", f"Unknown {drive_key}: {raw_drive}")
                rel = self._rel_from_abs(serial, raw_path)
                if rel is None:
                    return None, (
                        "path_outside_drive",
                        f"{path_key} '{raw_path}' is not inside drive {serial}.",
                    )
            if serial is None:
                serial = self.infer_drive(raw_path)
                if serial is None:
                    return None, (
                        "unknown_drive",
                        f"Cannot determine drive for absolute {path_key} '{raw_path}'.",
                    )
                rel = self._rel_from_abs(serial, raw_path)
                if rel is None:
                    rel = raw_path.replace("\\", "/").lstrip("/")
        else:
            # Relative path.
            serial = self.resolve_drive(raw_drive) if raw_drive is not None else None
            if raw_drive is not None and serial is None:
                return None, ("unknown_drive", f"Unknown {drive_key}: {raw_drive}")
            rel = raw_path.replace("\\", "/").strip()
            while rel.startswith("./"):
                rel = rel[2:]
            if serial is None:
                # Infer from unique relative path in catalog.
                matches = {
                    f.volume_serial.upper()
                    for f in self.files
                    if f.rel_path.lower() == rel.lower().rstrip("/")
                }
                if len(matches) == 1:
                    serial = next(iter(matches))
            if serial is None:
                return None, (
                    "unknown_drive",
                    f"Missing or unknown {drive_key} for relative {path_key}: {raw_path}",
                )

        rel = (rel or "").replace("\\", "/").strip("/")
        if cat_file is None:
            cat_file = self.file_by_serial_rel.get((serial, rel.lower()))
        root = self.drive_root(serial)
        abs_p = os.path.join(root, *[p for p in rel.split("/") if p]) if root else rel
        return (
            {
                "drive": serial,
                "rel_path": rel,
                "abs_path": abs_p,
                "catalog_file": cat_file,
            },
            None,
        )

    def _effective_dest_rel(self, source_file: Optional[IndexedFile], dest_rel: str) -> str:
        dest_rel = (dest_rel or "").replace("\\", "/")
        if source_file is None:
            return dest_rel.strip("/")
        if dest_rel == "" or dest_rel.endswith("/"):
            joined = f"{dest_rel}{source_file.name}"
            return joined.strip("/")
        base = dest_rel.rstrip("/").rsplit("/", 1)[-1]
        if os.path.splitext(base)[1] == "":
            joined = f"{dest_rel.rstrip('/')}/{source_file.name}"
            return joined.strip("/")
        return dest_rel.strip("/")

    def check_overwrite_guardrail(
        self,
        source_pos: Dict[str, Any],
        dest_pos: Dict[str, Any],
        action: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        src_file: Optional[IndexedFile] = source_pos.get("catalog_file")
        dest_serial = dest_pos["drive"]
        dest_rel = dest_pos["rel_path"]
        eff_dest_rel = self._effective_dest_rel(src_file, dest_rel)
        dest_file = self.file_by_serial_rel.get((dest_serial, eff_dest_rel.lower()))
        overwrite = bool(action.get("overwrite", False))

        if src_file is not None:
            # Never overwrite a known larger master with a smaller/trimmed clip.
            if dest_file is not None and dest_file.size > src_file.size:
                return (
                    "overwrite_larger_master",
                    f"Refusing to overwrite larger file ({format_size(dest_file.size)}) at "
                    f"{dest_file.full_path} with smaller source ({format_size(src_file.size)}).",
                )
            # Explicit collision-pair check: trimmed/smaller other -> master.
            for coll in self.findings.suspected_collisions:
                src_is_other = (
                    norm_path_key(coll.other_file.full_path) == norm_path_key(src_file.full_path)
                    or (
                        coll.other_file.volume_serial.upper() == src_file.volume_serial.upper()
                        and coll.other_file.rel_path.lower() == src_file.rel_path.lower()
                    )
                )
                if not src_is_other:
                    continue
                master = coll.master_file
                dest_is_master = (
                    master.volume_serial.upper() == dest_serial
                    and master.rel_path.lower() in (dest_rel.lower().rstrip("/"), eff_dest_rel.lower())
                )
                if dest_is_master:
                    return (
                        "overwrite_larger_master",
                        "Guardrail: AI cannot overwrite a larger/longer master or camera collision "
                        "media file with a smaller trimmed clip.",
                    )
            if overwrite and dest_file is not None and dest_file.size == src_file.size:
                if dest_file.full_sha256 and src_file.full_sha256 and dest_file.full_sha256 != src_file.full_sha256:
                    return (
                        "overwrite_collision_master",
                        "Guardrail: refusing to overwrite a same-size, different-bytes camera collision file.",
                    )
        return None

    def validate_action(
        self, idx: int, action: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], Optional[RejectedAction]]:
        lower_keys = {str(k).lower(): k for k in action.keys()}
        action_type = str(
            action.get("action") or action.get("action_type") or ""
        ).strip().upper()

        def reject(rule: str, reason: str):
            return None, RejectedAction(
                index=idx,
                action_type=action_type or "(missing)",
                reason=reason,
                rule=rule,
                action=action,
            )

        # Guardrail 1: no hard deletes / delete flags.
        for forbidden in FORBIDDEN_DELETE_KEYS:
            if forbidden in lower_keys and bool(action.get(lower_keys[forbidden])):
                return reject(
                    "no_hard_delete",
                    f"Guardrail: destructive flag '{lower_keys[forbidden]}' is forbidden. "
                    "DriveRadar never hard-deletes files or source folders.",
                )
        for forbidden in FORBIDDEN_VERIFY_BYPASS_KEYS:
            if forbidden in lower_keys and bool(action.get(lower_keys[forbidden])):
                return reject(
                    "sha256_verification_required",
                    f"Guardrail: '{lower_keys[forbidden]}' is forbidden. Full SHA-256 verification "
                    "cannot be bypassed.",
                )
        if any(tok in action_type for tok in ("DELETE", "REMOVE", "WIPE", "ERASE", "PURGE")):
            return reject(
                "no_hard_delete",
                f"Guardrail: action '{action_type}' requests deletion. Hard deletes are impossible in DriveRadar.",
            )
        if action_type not in ALLOWED_ACTIONS:
            return reject(
                "unknown_action",
                f"Unknown action '{action_type}'. Allowed: {', '.join(sorted(ALLOWED_ACTIONS))}.",
            )

        if action_type == "QUARANTINE_DUPLICATES":
            return self._validate_quarantine(idx, action, reject)
        if action_type == "COPY_BACKUP":
            return self._validate_copy_move(idx, action, reject, move_project=False)
        if action_type == "MOVE_PROJECT":
            return self._validate_copy_move(idx, action, reject, move_project=True)
        if action_type == "RESCUE_UNIQUE":
            return self._validate_rescue(idx, action, reject)
        return reject("unknown_action", f"Unsupported action '{action_type}'.")

    def _validate_quarantine(self, idx, action, reject):
        cluster_id_raw = action.get("cluster_id")
        cluster: Optional[DuplicateCluster] = None
        if cluster_id_raw is not None:
            try:
                cluster_id = int(cluster_id_raw)
            except (TypeError, ValueError):
                return reject("invalid_cluster", f"Invalid cluster_id: {cluster_id_raw}")
            cluster = self.findings.cluster_by_id(cluster_id)
            if cluster is None:
                return reject("unknown_cluster", f"Cluster {cluster_id} does not exist in findings.")
        else:
            paths = action.get("duplicate_paths") or action.get("paths") or []
            matched = set()
            for p in paths:
                for c in self.findings.clusters:
                    for cand in c.duplicates:
                        if self._path_matches_file(p, cand.file):
                            matched.add(c.cluster_id)
            if len(matched) == 1:
                cluster = self.findings.cluster_by_id(next(iter(matched)))
            else:
                return reject("invalid_cluster", "QUARANTINE_DUPLICATES requires a valid cluster_id.")

        v_method = cluster.verification_method or cluster.verification
        if not cluster.verified or v_method not in ALLOWED_CLUSTER_VERIFICATIONS:
            return reject(
                "sha256_verification_required",
                f"Cluster {cluster.cluster_id} is not verified ({v_method}); quarantine is forbidden.",
            )

        unique_keys = self.findings.unique_collect_path_keys()
        requested = action.get("duplicate_paths")
        if requested is None:
            requested = action.get("paths")
        if requested is not None and not isinstance(requested, list):
            return reject("invalid_paths", "duplicate_paths must be a list of paths.")
        if requested is not None and len(requested) == 0:
            requested = None

        duplicate_candidates = {id(c): c for c in cluster.duplicates}
        selected: List[Any] = []
        if requested is None:
            selected = [c for c in cluster.duplicates if c.can_quarantine]
        else:
            for p in requested:
                p_str = str(p)
                p_key = norm_path_key(p_str)
                if p_key in unique_keys:
                    return reject(
                        "cannot_quarantine_unique_collect",
                        f"Guardrail: '{p_str}' is a unique asset inside a Collect/Cleanup folder and is protected.",
                    )
                if self._path_matches_file(p_str, cluster.master):
                    return reject(
                        "cannot_quarantine_master",
                        f"Guardrail: '{p_str}' is the MASTER copy of cluster {cluster.cluster_id}.",
                    )
                found = None
                for cand in cluster.duplicates:
                    if self._path_matches_file(p_str, cand.file):
                        found = cand
                        break
                if found is None:
                    # Distinguish a protected unique asset from an arbitrary path.
                    for a in self.findings.unique_collect_assets:
                        if self._path_matches_file(p_str, a.file):
                            return reject(
                                "cannot_quarantine_unique_collect",
                                f"Guardrail: '{p_str}' is a protected unique Collect asset.",
                            )
                    return reject(
                        "not_a_duplicate_in_cluster",
                        f"Guardrail: '{p_str}' is not a duplicate candidate in verified cluster {cluster.cluster_id}.",
                    )
                if found.is_protected or not found.can_quarantine:
                    return reject(
                        "protected_file",
                        f"Guardrail: '{found.file.full_path}' is a protected file type and cannot be quarantined.",
                    )
                selected.append(found)

        if not selected:
            return reject(
                "no_quarantinable_duplicates",
                "No quarantine-eligible duplicate candidates selected (all are protected or none provided).",
            )

        # Deduplicate selection.
        seen = set()
        files_payload = []
        cluster_quick = cluster.quick_hash or (cluster.master.quick_hash if cluster.master else "") or ""
        master_info = {
            "volume_serial": cluster.master.volume_serial.upper(),
            "rel_path": cluster.master.rel_path,
            "full_path": cluster.master.full_path,
            "size": int(cluster.master.size),
            "quick_hash": cluster.master.quick_hash or cluster_quick,
        }
        for cand in selected:
            key = norm_path_key(cand.file.full_path)
            if key in seen:
                continue
            seen.add(key)
            files_payload.append(
                {
                    "volume_serial": cand.file.volume_serial.upper(),
                    "rel_path": cand.file.rel_path,
                    "full_path": cand.file.full_path,
                    "name": cand.file.name,
                    "size": int(cand.file.size),
                    "sha256": cluster.sha256 or "",
                    "quick_hash": cand.file.quick_hash or cluster_quick,
                }
            )
        return (
            {
                "action": "QUARANTINE_DUPLICATES",
                "cluster_id": cluster.cluster_id,
                "sha256": cluster.sha256 or "",
                "quick_hash": cluster_quick,
                "verification_method": v_method,
                "size": int(cluster.size),
                "master": master_info,
                "files": files_payload,
                "requires_full_sha256": bool(cluster.sha256),
                "reason": str(action.get("reason", "") or cluster.reason),
                "original_action_index": idx,
            },
            None,
        )

    def _validate_copy_move(self, idx, action, reject, move_project: bool):
        source_pos, err = self.resolve_position(action, "source_path", "source_drive")
        if err:
            return reject(err[0], err[1])
        dest_pos, err = self.resolve_position(action, "dest_path", "dest_drive")
        if err:
            return reject(err[0], err[1])

        src_file: Optional[IndexedFile] = source_pos.get("catalog_file")
        src_rel = source_pos["rel_path"]
        src_serial = source_pos["drive"]
        dest_serial = dest_pos["drive"]
        dest_rel = dest_pos["rel_path"]

        if src_serial == dest_serial and src_rel.lower() == dest_rel.lower():
            return reject("same_source_destination", "Source and destination are identical.")

        # Validate source exists in catalog (file or folder prefix / folder row).
        source_is_dir = src_file is None
        if source_is_dir:
            if src_rel == "":
                source_exists = True
            else:
                prefix = src_rel.lower().rstrip("/") + "/"
                source_exists = (
                    (src_serial, src_rel.lower().rstrip("/")) in self.folder_by_serial_rel
                    or any(
                        f.volume_serial.upper() == src_serial and f.rel_path.lower().startswith(prefix)
                        for f in self.files
                    )
                    or os.path.isdir(os.path.join(self.drive_root(src_serial), *src_rel.split("/")))
                )
            if not source_exists:
                return reject(
                    "unknown_source_path",
                    f"Source folder '{src_rel or src_serial}' was not found in the catalog or on disk.",
                )

        guard = self.check_overwrite_guardrail(source_pos, dest_pos, action)
        if guard:
            return reject(guard[0], guard[1])

        action_name = "MOVE_PROJECT" if move_project else "COPY_BACKUP"
        payload = {
            "action": action_name,
            "source_drive": src_serial,
            "source_path": src_rel,
            "dest_drive": dest_serial,
            "dest_path": dest_rel,
            "source_is_dir": source_is_dir,
            "reason": str(action.get("reason", "") or ""),
            "original_action_index": idx,
            "requires_full_sha256": True,
        }
        if src_file is not None:
            payload["expected_sha256"] = src_file.full_sha256 or ""
            payload["source_size"] = src_file.size
        if move_project:
            payload["quarantine_source_after_verify"] = True
        else:
            payload["overwrite"] = bool(action.get("overwrite", False))
        return payload, None

    def _validate_rescue(self, idx, action, reject):
        source_pos, err = self.resolve_position(action, "source_path", "source_drive")
        if err:
            return reject(err[0], err[1])
        dest_pos, err = self.resolve_position(action, "dest_path", "dest_drive")
        if err:
            return reject(err[0], err[1])

        src_file: Optional[IndexedFile] = source_pos.get("catalog_file")
        asset = None
        if src_file is not None:
            asset = self.unique_asset_by_keys.get(norm_path_key(src_file.full_path))
        if asset is None:
            src_rel = source_pos["rel_path"]
            asset = self.unique_asset_by_keys.get(
                f"{source_pos['drive']}::{src_rel.lower()}"
            ) or self.unique_asset_by_keys.get(norm_path_key(src_rel))
        if asset is None:
            return reject(
                "not_a_unique_collect_asset",
                "Guardrail: RESCUE_UNIQUE may only target a protected unique asset inside a Collect/Cleanup folder.",
            )

        # Ensure the resolved source corresponds to the protected asset.
        if src_file is None:
            src_file = asset.file
            source_pos = dict(source_pos)
            source_pos["catalog_file"] = src_file
            source_pos["drive"] = asset.file.volume_serial.upper()
            source_pos["rel_path"] = asset.file.rel_path

        guard = self.check_overwrite_guardrail(source_pos, dest_pos, action)
        if guard:
            return reject(guard[0], guard[1])

        return (
            {
                "action": "RESCUE_UNIQUE",
                "source_drive": asset.file.volume_serial.upper(),
                "source_path": asset.file.rel_path,
                "dest_drive": dest_pos["drive"],
                "dest_path": dest_pos["rel_path"],
                "source_is_dir": False,
                "expected_sha256": asset.file.full_sha256 or "",
                "source_size": asset.file.size,
                "protected": True,
                "requires_full_sha256": True,
                "reason": str(action.get("reason", "") or asset.reason),
                "original_action_index": idx,
            },
            None,
        )

    def _path_matches_file(self, p: str, f: IndexedFile) -> bool:
        if p is None:
            return False
        p_str = str(p).strip()
        if not p_str:
            return False
        p_key = norm_path_key(p_str)
        if p_key == norm_path_key(f.full_path):
            return True
        p_norm = p_str.replace("\\", "/").strip("/").lower()
        if p_norm == f.rel_path.lower().strip("/"):
            return True
        if p_norm == f.full_path.replace("\\", "/").strip("/").lower():
            return True
        if "::" in p_str:
            a, b = p_str.split("::", 1)
            if a.strip().upper() == f.volume_serial.upper() and b.replace("\\", "/").strip("/").lower() == f.rel_path.lower():
                return True
        return False


def validate_ai_plan(
    plan: AIPlan, engine: RadarEngine, findings: RadarFindings
) -> PlanValidationResult:
    """Validate every action in an imported AI plan against hard guardrails.

    Unsafe actions are never silently dropped or rewritten: they are returned in
    ``result.rejected`` with a rule id and clear human-readable reason.
    """
    validator = _PlanValidator(engine, findings)
    result = PlanValidationResult(plan=plan)
    for idx, action in enumerate(plan.actions):
        safe_action, rejected = validator.validate_action(idx, action)
        if safe_action is not None:
            result.safe_actions.append(safe_action)
        elif rejected is not None:
            result.rejected.append(rejected)
    return result


def import_ai_plan(
    text_or_dict: Any, engine: RadarEngine, findings: RadarFindings
) -> PlanValidationResult:
    plan = parse_ai_plan(text_or_dict)
    return validate_ai_plan(plan, engine, findings)
