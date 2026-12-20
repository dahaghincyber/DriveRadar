# -*- coding: utf-8 -*-
import copy
import json

import pytest

from radar_core import ai_bridge
from radar_core.ai_bridge import (
    AIPlanError,
    build_ai_brief,
    export_ai_brief,
    import_ai_plan,
    parse_ai_plan,
    validate_ai_plan,
)


def _cluster_for(findings, duplicate_rel):
    for c in findings.clusters:
        for d in c.duplicates:
            if d.file.rel_path == duplicate_rel:
                return c, d
    raise AssertionError(f"cluster for {duplicate_rel} not found")


def _plan(actions):
    return {
        "schema_version": "1.0",
        "summary": "test plan",
        "advice": ["Keep masters safe."],
        "actions": actions,
    }


def test_export_ai_brief_contains_all_sections(fleet_env, tmp_path):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    out = tmp_path / "DriveRadar_AI_Brief.txt"
    res = export_ai_brief(engine, findings, output_path=str(out), calendar="gregorian")
    assert out.is_file()
    assert res["path"] == str(out)
    text = out.read_text(encoding="utf-8")
    assert text == res["content"]
    assert len(text.encode("utf-8")) == res["bytes"]

    assert "DRIVERADAR AI BRIEF" in text
    assert "schema_version: 1.0" in text
    assert "FLEET CAPACITY TABLE" in text
    assert "AA000001" in text and "BB000002" in text
    assert "Archive A" in text and "Archive B" in text
    assert "ASCII TREE MAPS" in text
    assert "──" in text
    assert "Rush" in text and "Archive_Big" in text
    assert "DUPLICATE CLUSTERS" in text
    assert "PROTECTED UNIQUE" in text
    assert "Collect/music.wav" in text or "Collect\\music.wav" in text
    assert "SUSPECTED TRIMMED CLIPS" in text
    assert "C0001.MP4" in text
    assert "SINGLE-COPY HIGH-RISK FOLDERS" in text
    assert "Archive_Big" in text
    assert "STRICT SYSTEM PROMPT" in text
    assert "QUARANTINE_DUPLICATES" in text
    assert "COPY_BACKUP" in text
    assert "MOVE_PROJECT" in text
    assert "RESCUE_UNIQUE" in text
    assert '"schema_version": "1.0"' in text
    assert "NON-NEGOTIABLE SAFETY RULES" in text
    assert "NEVER propose hard deletes" in text
    assert "Full SHA-256 verification is mandatory" in text
    # Same brief builder is deterministic w.r.t. content except timestamp line.
    again = build_ai_brief(engine, findings, calendar="gregorian")
    assert "DRIVERADAR AI BRIEF" in again
    assert "QUARANTINE_DUPLICATES" in again


def test_parse_ai_plan_from_prose_and_direct_json():
    payload = _plan([
        {"action": "COPY_BACKUP", "source_drive": "AA000001", "source_path": "Rush/clip.mp4",
         "dest_drive": "BB000002", "dest_path": "Backups/", "reason": "backup"}
    ])
    direct = parse_ai_plan(payload)
    assert direct.schema_version == "1.0"
    assert len(direct.actions) == 1
    assert direct.summary == "test plan"

    prose = (
        "Here is my advice: keep the larger master and quarantine only verified duplicates.\n\n"
        "```json\n" + json.dumps(payload) + "\n```\n\n"
        "Done."
    )
    parsed = parse_ai_plan(prose)
    assert parsed.schema_version == "1.0"
    assert parsed.actions[0]["action"] == "COPY_BACKUP"
    assert parsed.advice == ["Keep masters safe."]

    # JSON object embedded in prose without fences also parses.
    embedded = parse_ai_plan("Advice first. " + json.dumps(payload) + " end.")
    assert embedded.actions[0]["action"] == "COPY_BACKUP"

    with pytest.raises(AIPlanError):
        parse_ai_plan("no plan here at all")
    bad_schema = dict(payload)
    bad_schema["schema_version"] = "0.9"
    with pytest.raises(AIPlanError):
        parse_ai_plan(bad_schema)
    missing_schema = {"actions": []}
    with pytest.raises(AIPlanError):
        parse_ai_plan(missing_schema)


def test_guardrail_valid_quarantine_and_unique_rescue(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    cluster, dup = _cluster_for(findings, "Copied_/clip.mp4")
    plan = parse_ai_plan(_plan([
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": [dup.file.full_path], "reason": "verified duplicate"},
        {"action": "RESCUE_UNIQUE", "source_drive": "BB000002",
         "source_path": "Collect/music.wav", "dest_drive": "AA000001",
         "dest_path": "Rescued/", "reason": "protect unique music"},
    ]))
    res = validate_ai_plan(plan, engine, findings)
    assert res.is_fully_safe, [r.to_dict() for r in res.rejected]
    assert res.safe_count == 2
    q = res.safe_actions[0]
    assert q["action"] == "QUARANTINE_DUPLICATES"
    assert q["cluster_id"] == cluster.cluster_id
    assert q["sha256"] == cluster.sha256
    assert q["files"][0]["volume_serial"] == "BB000002"
    assert q["files"][0]["rel_path"] == "Copied_/clip.mp4"
    assert q["requires_full_sha256"] is True
    r = res.safe_actions[1]
    assert r["action"] == "RESCUE_UNIQUE"
    assert r["source_path"] == "Collect/music.wav"
    assert r["dest_drive"] == "AA000001"
    assert r["protected"] is True
    assert r["requires_full_sha256"] is True


def test_guardrail_rejects_hard_delete_and_bypass_flags(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    cluster, dup = _cluster_for(findings, "Copied_/clip.mp4")
    plan = parse_ai_plan(_plan([
        {"action": "DELETE_FILES", "paths": [dup.file.full_path]},
        {"action": "HARD_DELETE", "cluster_id": cluster.cluster_id},
        {"action": "MOVE_PROJECT", "source_drive": "AA000001", "source_path": "Rush/clip.mp4",
         "dest_drive": "BB000002", "dest_path": "Moved/", "delete_source": True},
        {"action": "MOVE_PROJECT", "source_drive": "AA000001", "source_path": "Rush/clip.mp4",
         "dest_drive": "BB000002", "dest_path": "Moved/", "skip_verification": True},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "bypass_sha256": True},
    ]))
    res = validate_ai_plan(plan, engine, findings)
    assert res.safe_count == 0
    assert res.rejected_count == 5
    rules = [r.rule for r in res.rejected]
    assert rules[:2] == ["no_hard_delete", "no_hard_delete"]
    assert rules[2] == "no_hard_delete"
    assert rules[3] == "sha256_verification_required"
    assert rules[4] == "sha256_verification_required"
    assert all(r.reason for r in res.rejected)


def test_guardrail_rejects_unverified_master_and_unique_collect(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    cluster, dup = _cluster_for(findings, "Copied_/clip.mp4")
    unique_music = findings.unique_collect_assets[0].file.full_path

    # Unverified cluster must never be quarantined.
    unverified = copy.deepcopy(cluster)
    unverified.cluster_id = 999
    unverified.verified = False
    unverified.verification = "pending"
    findings.clusters.append(unverified)

    plan = parse_ai_plan(_plan([
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": [cluster.master.full_path]},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": 999,
         "duplicate_paths": [dup.file.full_path]},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": [unique_music]},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": ["Rush/not-a-duplicate.mp4"]},
    ]))
    res = validate_ai_plan(plan, engine, findings)
    assert res.safe_count == 0
    rules = [r.rule for r in res.rejected]
    assert rules[0] == "cannot_quarantine_master"
    assert rules[1] == "sha256_verification_required"
    assert rules[2] == "cannot_quarantine_unique_collect"
    assert rules[3] == "not_a_duplicate_in_cluster"
    for r in res.rejected:
        assert r.reason


def test_guardrail_rejects_overwriting_larger_master_with_trimmed_clip(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    plan = parse_ai_plan(_plan([
        {"action": "MOVE_PROJECT", "source_drive": "BB000002",
         "source_path": "Collect/C0001.MP4", "dest_drive": "AA000001",
         "dest_path": "Rush/C0001.MP4", "overwrite": True,
         "reason": "replace master with smaller clip"},
        {"action": "COPY_BACKUP", "source_drive": "BB000002",
         "source_path": "Collect/C0001.MP4", "dest_drive": "AA000001",
         "dest_path": "Rush/C0001.MP4", "overwrite": True},
        {"action": "RESCUE_UNIQUE", "source_drive": "BB000002",
         "source_path": "Collect/Scene1.mp4", "dest_drive": "AA000001",
         "dest_path": "Rescued/"},
    ]))
    res = validate_ai_plan(plan, engine, findings)
    assert res.safe_count == 0
    assert res.rejected_count == 3
    assert res.rejected[0].rule == "overwrite_larger_master"
    assert res.rejected[1].rule == "overwrite_larger_master"
    assert res.rejected[2].rule == "not_a_unique_collect_asset"
    assert "larger" in res.rejected[0].reason.lower()


def test_guardrail_mixed_plan_flags_unsafe_and_keeps_safe(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    cluster, dup = _cluster_for(findings, "Collect/Scene1.mp4")
    payload = _plan([
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": [dup.file.full_path], "reason": "verified"},
        {"action": "DELETE_FILES", "paths": [cluster.master.full_path]},
        {"action": "QUARANTINE_DUPLICATES", "cluster_id": cluster.cluster_id,
         "duplicate_paths": [cluster.master.full_path]},
    ])
    raw = "Advice line\n```json\n" + json.dumps(payload) + "\n```"
    res = import_ai_plan(raw, engine, findings)
    assert res.safe_count == 1
    assert res.rejected_count == 2
    assert res.is_fully_safe is False
    assert res.rejected[0].rule == "no_hard_delete"
    assert res.rejected[1].rule == "cannot_quarantine_master"
    d = res.to_dict()
    assert d["safe_count"] == 1 and d["rejected_count"] == 2
    assert d["rejected"][0]["action_type"] == "DELETE_FILES"
    assert d["rejected"][0]["reason"]
    assert d["plan"]["schema_version"] == "1.0"


def test_guardrail_copy_backup_folder_is_safe(fleet_env):
    engine = fleet_env["engine"]
    findings = fleet_env["findings"]
    plan = parse_ai_plan(_plan([
        {"action": "COPY_BACKUP", "source_drive": "AA000001",
         "source_path": "Archive_Big", "dest_drive": "BB000002",
         "dest_path": "Backups/Archive_Big/", "reason": "backup single copy risk"}
    ]))
    res = validate_ai_plan(plan, engine, findings)
    assert res.is_fully_safe
    act = res.safe_actions[0]
    assert act["action"] == "COPY_BACKUP"
    assert act["source_drive"] == "AA000001"
    assert act["dest_drive"] == "BB000002"
    assert act["source_is_dir"] is True
    assert act["requires_full_sha256"] is True
