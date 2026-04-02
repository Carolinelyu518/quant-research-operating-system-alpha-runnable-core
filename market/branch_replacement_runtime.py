#!/usr/bin/env python3
"""Create a bounded replacement descendant branch after human rejection."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict

from market.experiment_batch_runtime import create_experiment_batch
from market.human_review_checkpoint_runtime import (
    create_human_review_checkpoint,
    load_human_review_checkpoint,
    mark_checkpoint_replaced,
)
from market.next_generation_batch_runtime import build_next_generation_batch
from market.thesis_priority_support import priority_state_entry_for_alpha


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "branch_replacement"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
EXPERIMENT_BATCH_OBJECTS_DIR = ROOT / "market" / "runtime" / "experiment_batch" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(record_id: str) -> Path:
    return OBJECTS_DIR / f"{record_id}.json"


def _history_path(record_id: str) -> Path:
    return HISTORY_DIR / f"{record_id}.json"


def _registry_path(record_id: str) -> Path:
    return REGISTRY_DIR / f"{record_id}.registry.json"


def _unique_replacement_batch_id(base_batch_id: str) -> str:
    if not (EXPERIMENT_BATCH_OBJECTS_DIR / f"{base_batch_id}.json").exists():
        return base_batch_id
    replacement_index = 1
    while True:
        candidate = f"{base_batch_id}-repl{replacement_index}"
        if not (EXPERIMENT_BATCH_OBJECTS_DIR / f"{candidate}.json").exists():
            return candidate
        replacement_index += 1


def create_branch_replacement(alpha_id: str, rejected_checkpoint_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    rejected = load_human_review_checkpoint(rejected_checkpoint_id)
    batch = build_next_generation_batch(alpha_id)
    priority_state = priority_state_entry_for_alpha(alpha_id)
    original_batch_id = batch["experiment_batch_id"]
    replacement_batch_id = _unique_replacement_batch_id(original_batch_id)

    batch["experiment_batch_id"] = replacement_batch_id
    batch["created_at"] = _now_iso()
    batch["runtime_profile"] = {
        **batch.get("runtime_profile", {}),
        "branch_mode": "human_replacement",
    }
    batch["source_refs"] = {
        **batch.get("source_refs", {}),
        "rejected_checkpoint_id": rejected_checkpoint_id,
        "rejected_experiment_batch_id": rejected.get("experiment_batch_id"),
    }
    priority_hints = list(batch.get("search_definition", {}).get("priority_hints", []))
    skeptic_constraints = list(batch.get("constraints", {}).get("skeptic_constraints", []))
    gating_rules = list(batch.get("state_modeling", {}).get("gating_rules", []))

    priority_hints.append(
        "Human review rejected the previous descendant branch; replacement must be tighter, not merely different."
    )
    if rejected.get("decision_note"):
        priority_hints.append(f"Human rejection note: {rejected['decision_note']}")
        skeptic_constraints.append(
            f"Human rejection carry-forward: {rejected['decision_note']}"
        )
    gating_rules.append("replacement_branch_requires_stronger_consensus")
    if priority_state:
        priority_hints.append(
            f"Replacement inherits thesis priority state {priority_state['thesis_priority_state_id']}: {priority_state.get('effective_priority_band')}/{priority_state.get('autospawn_policy')}."
        )
        skeptic_constraints.append(
            f"Replacement branch must respect thesis-level pacing and scope control: {priority_state.get('effective_priority_band')}/{priority_state.get('autospawn_policy')}."
        )
        if priority_state.get("autospawn_policy") == "throttle":
            gating_rules.append("replacement_branch_scope_must_not_expand")
        elif priority_state.get("autospawn_policy") in {"manual_only", "block"}:
            gating_rules.append("replacement_branch_requires_manual_scope_release")

    batch["search_definition"]["priority_hints"] = list(dict.fromkeys(priority_hints))
    batch["constraints"]["skeptic_constraints"] = list(dict.fromkeys(skeptic_constraints))
    batch["state_modeling"]["gating_rules"] = list(dict.fromkeys(gating_rules))
    batch["replacement_context"] = {
        "replacement_of_checkpoint_id": rejected_checkpoint_id,
        "replacement_of_experiment_batch_id": rejected.get("experiment_batch_id"),
        "replacement_reason": "human_rejection",
        "inherited_thesis_priority_state": {
            "thesis_priority_state_id": priority_state.get("thesis_priority_state_id") if priority_state else None,
            "effective_priority_band": priority_state.get("effective_priority_band") if priority_state else None,
            "autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
            "compute_budget_units": priority_state.get("compute_budget_units") if priority_state else None,
        },
    }

    batch_path = create_experiment_batch(batch)
    checkpoint_path = create_human_review_checkpoint(
        alpha_id=alpha_id,
        experiment_batch_id=replacement_batch_id,
    )
    replacement_checkpoint_id = Path(checkpoint_path).stem
    mark_checkpoint_replaced(
        rejected_checkpoint_id,
        replacement_experiment_batch_id=replacement_batch_id,
        replacement_checkpoint_id=replacement_checkpoint_id,
    )

    record = {
        "branch_replacement_id": f"branch-replacement-{replacement_batch_id}",
        "created_at": _now_iso(),
        "status": "replacement_pending_review",
        "alpha_id": alpha_id,
        "rejected_checkpoint_id": rejected_checkpoint_id,
        "rejected_experiment_batch_id": rejected.get("experiment_batch_id"),
        "replacement_experiment_batch_id": replacement_batch_id,
        "replacement_checkpoint_id": replacement_checkpoint_id,
        "replacement_batch_path": str(batch_path),
        "thesis_priority_state": {
            "thesis_priority_state_id": priority_state.get("thesis_priority_state_id") if priority_state else None,
            "effective_priority_band": priority_state.get("effective_priority_band") if priority_state else None,
            "autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
            "compute_budget_units": priority_state.get("compute_budget_units") if priority_state else None,
        },
    }
    record_id = record["branch_replacement_id"]
    _write_json(_object_path(record_id), record)
    _write_json(_history_path(record_id), record)
    _write_json(_registry_path(record_id), record)
    return record
