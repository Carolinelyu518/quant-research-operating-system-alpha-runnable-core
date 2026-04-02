#!/usr/bin/env python3
"""Run a bounded multi-step alpha autoloop over descendant generations."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.branch_replacement_runtime import create_branch_replacement
from market.human_review_checkpoint_runtime import (
    create_human_review_checkpoint,
    latest_open_checkpoint_for_alpha,
    latest_rejected_checkpoint_for_alpha,
    load_human_review_checkpoint,
    mark_checkpoint_consumed,
)
from market.next_generation_batch_runtime import compile_next_generation_batch
from market.spawned_track_first_evidence_loop_runtime import run_spawned_track_first_evidence_loop
from market.thesis_priority_support import priority_state_entry_for_alpha


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "alpha_autoloop"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(loop_id: str) -> Path:
    return OBJECTS_DIR / f"{loop_id}.json"


def _history_path(loop_id: str, run_index: int) -> Path:
    return HISTORY_DIR / f"{loop_id}.run{run_index}.json"


def _registry_path(loop_id: str) -> Path:
    return REGISTRY_DIR / f"{loop_id}.registry.json"


def _loop_policy_for_alpha(alpha_id: str) -> Dict[str, Any]:
    entry = priority_state_entry_for_alpha(alpha_id)
    if not entry:
        return {
            "priority_state_present": False,
            "effective_priority_band": None,
            "autospawn_policy": "allow",
            "compute_budget_units": None,
            "max_cycles_per_run": 2,
            "force_human_review": False,
            "blocked": False,
            "reason": "no thesis priority state present",
        }

    band = entry.get("effective_priority_band")
    policy = entry.get("autospawn_policy") or "allow"
    budget = entry.get("compute_budget_units")
    max_cycles = 2
    force_human_review = False
    blocked = False
    reason = entry.get("source_reason") or "priority-state governed"

    if policy == "allow":
        max_cycles = 2 if band == "high" else 1
    elif policy == "throttle":
        max_cycles = 1
        force_human_review = True
    elif policy == "manual_only":
        max_cycles = 1
        force_human_review = True
    elif policy == "block":
        max_cycles = 0
        force_human_review = True
        blocked = True

    return {
        "priority_state_present": True,
        "effective_priority_band": band,
        "autospawn_policy": policy,
        "compute_budget_units": budget,
        "max_cycles_per_run": max_cycles,
        "force_human_review": force_human_review,
        "blocked": blocked,
        "reason": reason,
    }


def run_alpha_autoloop(alpha_id: str, *, cycles: int = 1, require_human_approval: bool = False) -> Path:
    ensure_runtime_layout()
    if cycles < 1:
        raise ValueError("cycles must be >= 1")

    loop_id = f"alpha-autoloop-{alpha_id}"
    run_index = 1
    existing_path = _object_path(loop_id)
    if existing_path.exists():
        existing = _read_json(existing_path)
        run_index = int(existing.get("run_index", 0)) + 1

    loop_policy = _loop_policy_for_alpha(alpha_id)
    effective_cycles = min(cycles, int(loop_policy.get("max_cycles_per_run", cycles) or 0))
    effective_require_human_approval = require_human_approval or bool(loop_policy.get("force_human_review"))

    if loop_policy.get("blocked") or effective_cycles < 1:
        record = {
            "alpha_autoloop_id": loop_id,
            "run_index": run_index,
            "created_at": _now_iso(),
            "status": "paused_by_thesis_priority",
            "alpha_id": alpha_id,
            "cycles_requested": cycles,
            "cycles_completed": 0,
            "cycle_records": [],
            "loop_policy": {
                "compile_stage": "next_generation_batch_runtime",
                "branch_replacement_stage": "branch_replacement_runtime",
                "evidence_stage": "spawned_track_first_evidence_loop_runtime",
                "safety": "bounded descendant loops only; no assetization or capital actions",
                "human_review_stage": "pre_descendant_evidence" if effective_require_human_approval else None,
                "thesis_priority_state": loop_policy,
            },
        }
        _write_json(_object_path(loop_id), record)
        _write_json(_history_path(loop_id, run_index), record)
        _write_json(_registry_path(loop_id), record)
        return _object_path(loop_id)

    cycle_records: List[Dict[str, Any]] = []
    for cycle in range(1, effective_cycles + 1):
        checkpoint = latest_open_checkpoint_for_alpha(alpha_id)
        if checkpoint:
            batch_id = checkpoint["experiment_batch_id"]
            batch_path = ROOT / "market" / "runtime" / "experiment_batch" / "objects" / f"{batch_id}.json"
        else:
            rejected_checkpoint = latest_rejected_checkpoint_for_alpha(alpha_id)
            if rejected_checkpoint:
                replacement = create_branch_replacement(alpha_id, rejected_checkpoint["checkpoint_id"])
                batch_path = Path(replacement["replacement_batch_path"])
                batch_id = replacement["replacement_experiment_batch_id"]
                checkpoint = load_human_review_checkpoint(replacement["replacement_checkpoint_id"])
                cycle_records.append(
                    {
                        "cycle": cycle,
                        "replacement_of_checkpoint_id": rejected_checkpoint["checkpoint_id"],
                        "replacement_of_experiment_batch_id": rejected_checkpoint["experiment_batch_id"],
                        "replacement_experiment_batch_id": batch_id,
                        "replacement_checkpoint_id": checkpoint["checkpoint_id"],
                        "replacement_reason": "human_rejection",
                    }
                )
            else:
                batch_path = compile_next_generation_batch(alpha_id)
                batch_id = Path(batch_path).stem
                if effective_require_human_approval:
                    checkpoint_path = create_human_review_checkpoint(
                        alpha_id=alpha_id,
                        experiment_batch_id=batch_id,
                    )
                    checkpoint = load_human_review_checkpoint(Path(checkpoint_path).stem)
                else:
                    checkpoint = None

        if checkpoint and checkpoint.get("status") == "pending_human_review":
            cycle_records.append(
                {
                    "cycle": cycle,
                    "experiment_batch_id": batch_id,
                    "experiment_batch_path": str(batch_path),
                    "human_review_checkpoint_id": checkpoint["checkpoint_id"],
                    "human_review_status": checkpoint["status"],
                    "human_review_strictness": checkpoint.get("strictness_profile", {}).get("level"),
                    "stopped_before_evidence": True,
                }
            )
            record = {
                "alpha_autoloop_id": loop_id,
                "run_index": run_index,
                "created_at": _now_iso(),
                "status": "awaiting_human_review",
                "alpha_id": alpha_id,
                "cycles_requested": cycles,
                "cycles_completed": len([r for r in cycle_records if r.get("evidence_loop_id")]),
                "cycle_records": cycle_records,
                "loop_policy": {
                    "compile_stage": "next_generation_batch_runtime",
                    "branch_replacement_stage": "branch_replacement_runtime",
                    "evidence_stage": "spawned_track_first_evidence_loop_runtime",
                    "safety": "bounded descendant loops only; no assetization or capital actions",
                    "human_review_stage": "pre_descendant_evidence",
                    "thesis_priority_state": loop_policy,
                },
            }
            _write_json(_object_path(loop_id), record)
            _write_json(_history_path(loop_id, run_index), record)
            _write_json(_registry_path(loop_id), record)
            return _object_path(loop_id)

        evidence_path = run_spawned_track_first_evidence_loop(
            alpha_id=alpha_id,
            experiment_batch_id=batch_id,
        )
        evidence_obj = _read_json(evidence_path)
        if checkpoint and checkpoint.get("status") == "approved":
            mark_checkpoint_consumed(checkpoint["checkpoint_id"], evidence_obj.get("first_evidence_loop_id"))
        cycle_records.append(
            {
                "cycle": cycle,
                "experiment_batch_id": batch_id,
                "experiment_batch_path": str(batch_path),
                "human_review_checkpoint_id": checkpoint.get("checkpoint_id") if checkpoint else None,
                "human_review_status": checkpoint.get("status") if checkpoint else None,
                "evidence_loop_id": evidence_obj.get("first_evidence_loop_id"),
                "qualification_packet_id": evidence_obj.get("qualification_packet_id"),
                "candidate_verdict_id": evidence_obj.get("candidate_verdict_id"),
                "selection_round_id": evidence_obj.get("selection_round_id"),
                "operator_scorecard_id": evidence_obj.get("operator_scorecard_id"),
                "council_scorecard_id": evidence_obj.get("council_scorecard_id"),
            }
        )

    record = {
        "alpha_autoloop_id": loop_id,
        "run_index": run_index,
        "created_at": _now_iso(),
        "status": "completed",
        "alpha_id": alpha_id,
        "cycles_requested": cycles,
        "cycles_completed": len(cycle_records),
        "cycle_records": cycle_records,
        "loop_policy": {
            "compile_stage": "next_generation_batch_runtime",
            "branch_replacement_stage": "branch_replacement_runtime",
            "evidence_stage": "spawned_track_first_evidence_loop_runtime",
            "safety": "bounded descendant loops only; no assetization or capital actions",
            "human_review_stage": "pre_descendant_evidence" if effective_require_human_approval else None,
            "thesis_priority_state": loop_policy,
        },
    }
    _write_json(_object_path(loop_id), record)
    _write_json(_history_path(loop_id, run_index), record)
    _write_json(_registry_path(loop_id), record)
    return _object_path(loop_id)
