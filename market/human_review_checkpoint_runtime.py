#!/usr/bin/env python3
"""Human-in-the-loop checkpoints for bounded autoloop stages."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.council_scorecard_runtime import load_council_scorecard
from market.experiment_batch_runtime import load_experiment_batch
from market.operator_scorecard_runtime import load_operator_scorecard
from market.retro_packet_runtime import load_retro_packet
from market.selection_round_runtime import load_selection_round
from market.thesis_priority_support import priority_state_entry_for_alpha


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "human_review_checkpoint"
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


def _object_path(checkpoint_id: str) -> Path:
    return OBJECTS_DIR / f"{checkpoint_id}.json"


def _history_path(checkpoint_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{checkpoint_id}.{status}.json"


def _registry_path(checkpoint_id: str) -> Path:
    return REGISTRY_DIR / f"{checkpoint_id}.registry.json"


def _checkpoint_id(batch_id: str, stage: str) -> str:
    return f"human-review-{batch_id}-{stage}"


def load_human_review_checkpoint(checkpoint_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(checkpoint_id)
    if not path.exists():
        raise FileNotFoundError(f"Human review checkpoint not found: {path}")
    return _read_json(path)


def _write_checkpoint(obj: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    checkpoint_id = obj["checkpoint_id"]
    _write_json(_object_path(checkpoint_id), obj)
    _write_json(_history_path(checkpoint_id, obj.get("status", "unknown")), obj)
    _write_json(_registry_path(checkpoint_id), obj)
    return _object_path(checkpoint_id)


def _top_values(entries: List[Dict[str, Any]], key: str, limit: int = 5) -> List[str]:
    return [entry.get(key) for entry in entries[:limit] if entry.get(key)]


def latest_open_checkpoint_for_alpha(alpha_id: str, stage: str = "pre_descendant_evidence") -> Dict[str, Any] | None:
    ensure_runtime_layout()
    matches: List[Dict[str, Any]] = []
    for path in OBJECTS_DIR.glob("*.json"):
        obj = _read_json(path)
        if obj.get("alpha_id") != alpha_id or obj.get("review_stage") != stage:
            continue
        if obj.get("status") in {"pending_human_review", "approved"} and not obj.get("consumed_by_evidence_loop"):
            matches.append(obj)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def latest_rejected_checkpoint_for_alpha(alpha_id: str, stage: str = "pre_descendant_evidence") -> Dict[str, Any] | None:
    ensure_runtime_layout()
    matches: List[Dict[str, Any]] = []
    for path in OBJECTS_DIR.glob("*.json"):
        obj = _read_json(path)
        if obj.get("alpha_id") != alpha_id or obj.get("review_stage") != stage:
            continue
        if obj.get("status") == "rejected" and not obj.get("replacement_created"):
            matches.append(obj)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("reviewed_at") or item.get("created_at", ""), reverse=True)
    return matches[0]


def _strictness_profile(
    *,
    batch: Dict[str, Any],
    selection: Dict[str, Any],
    operator: Dict[str, Any],
    council: Dict[str, Any],
    retro: Dict[str, Any],
    priority_state: Dict[str, Any] | None,
) -> Dict[str, Any]:
    generation = int(batch.get("generation_context", {}).get("generation", 1))
    watchpoints = retro.get("retrospective", {}).get("watchpoints", [])
    population_size = int(selection.get("population_size", 0) or 0)
    top_operator_weights = [
        float(entry.get("rolling_weight", entry.get("current_weight", 0.0)))
        for entry in operator.get("operators", [])[:3]
    ]
    top_council_weights = [
        float(entry.get("rolling_weight", entry.get("current_weight", 0.0)))
        for entry in council.get("roles", [])[:3]
    ]
    operator_confidence = round(sum(top_operator_weights) / max(1, len(top_operator_weights)), 3)
    council_confidence = round(sum(top_council_weights) / max(1, len(top_council_weights)), 3)

    strictness_level = "normal"
    strictness_reasons: List[str] = []
    if generation >= 5:
        strictness_level = "strict"
        strictness_reasons.append("late-generation descendant: demand stronger evidence before spending another cycle")
    elif generation >= 3:
        strictness_level = "heightened"
        strictness_reasons.append("mid-generation descendant: branch should keep tightening, not merely keep rolling")
    if len(watchpoints) >= 4:
        strictness_level = "strict"
        strictness_reasons.append("watchpoint burden is elevated")
    elif len(watchpoints) >= 2 and strictness_level == "normal":
        strictness_level = "heightened"
        strictness_reasons.append("multiple unresolved watchpoints remain active")
    if population_size <= 1 and strictness_level == "normal":
        strictness_level = "heightened"
        strictness_reasons.append("branch diversity is low; avoid rolling a lone thesis branch too loosely")
    if operator_confidence < 1.0 or council_confidence < 1.0:
        strictness_reasons.append("support concentration is not yet strong enough to justify a loose approval bar")
        if strictness_level == "normal":
            strictness_level = "heightened"

    if priority_state:
        priority_band = priority_state.get("effective_priority_band")
        autospawn_policy = priority_state.get("autospawn_policy")
        budget_units = int(priority_state.get("compute_budget_units", 0) or 0)
        if autospawn_policy == "throttle":
            strictness_reasons.append("thesis priority state is throttled, so descendant approvals should stay tighter")
            if strictness_level == "normal":
                strictness_level = "heightened"
        elif autospawn_policy in {"manual_only", "block"}:
            strictness_level = "strict"
            strictness_reasons.append("thesis priority state requires manual-only or blocked posture")
        elif priority_band == "high" and budget_units >= 3:
            strictness_reasons.append("thesis still carries strong priority support, so a bounded next cycle remains plausible")

    approve_if = [
        "new guardrails still look directionally right",
        "no obvious over-expansion beyond the intended bounded scope",
        "the current watchpoints are still acceptable for another generation",
    ]
    reject_if = [
        "feature/gating additions look too loose or narrative-driven",
        "the branch should be replaced instead of rolled forward",
        "the current watchpoints imply the search should pause",
    ]
    if strictness_level in {"heightened", "strict"}:
        approve_if.append("the branch is visibly tighter or cleaner than the previous generation, not just different")
        reject_if.append("the branch mostly preserves the prior risk shape without materially improving discipline")
    if strictness_level == "strict":
        approve_if.append("cross-venue, weekend, and event-adjacent guardrails look materially stronger than the rejected baseline")
        reject_if.append("the replacement still depends on a narrow venue artifact, thin-liquidity window, or weak consensus gate")

    return {
        "level": strictness_level,
        "generation": generation,
        "watchpoint_count": len(watchpoints),
        "selection_population_size": population_size,
        "operator_confidence": operator_confidence,
        "council_confidence": council_confidence,
        "priority_band": priority_state.get("effective_priority_band") if priority_state else None,
        "autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
        "compute_budget_units": priority_state.get("compute_budget_units") if priority_state else None,
        "reasons": strictness_reasons,
        "approve_if": approve_if,
        "reject_if": reject_if,
    }


def create_human_review_checkpoint(
    *,
    alpha_id: str,
    experiment_batch_id: str,
    review_stage: str = "pre_descendant_evidence",
) -> Path:
    checkpoint_id = _checkpoint_id(experiment_batch_id, review_stage)
    existing_path = _object_path(checkpoint_id)
    if existing_path.exists():
        return existing_path

    batch = load_experiment_batch(experiment_batch_id)
    selection = load_selection_round(batch["source_refs"]["selection_round_id"])
    operator = load_operator_scorecard(batch["source_refs"]["operator_scorecard_id"])
    council = load_council_scorecard(batch["source_refs"]["council_scorecard_id"])
    retro = load_retro_packet(batch["source_refs"]["retro_packet_id"])
    priority_state = priority_state_entry_for_alpha(alpha_id)
    strictness = _strictness_profile(
        batch=batch,
        selection=selection,
        operator=operator,
        council=council,
        retro=retro,
        priority_state=priority_state,
    )

    payload = {
        "checkpoint_id": checkpoint_id,
        "created_at": _now_iso(),
        "status": "pending_human_review",
        "alpha_id": alpha_id,
        "experiment_batch_id": experiment_batch_id,
        "review_stage": review_stage,
        "review_reason": "descendant batch should be sanity-checked before another bounded evidence loop runs",
        "source_refs": batch.get("source_refs", {}),
        "summary": {
            "top_council_roles": council.get("top_weighted_roles", [])[:3],
            "top_operator_ids": operator.get("top_weighted_operators", [])[:5],
            "selection_round_id": selection.get("selection_round_id"),
            "selection_population_size": selection.get("population_size"),
            "feature_search_space_size": len(batch.get("search_definition", {}).get("feature_search_space", [])),
            "gating_rule_count": len(batch.get("state_modeling", {}).get("gating_rules", [])),
            "watchpoints": retro.get("retrospective", {}).get("watchpoints", [])[:5],
            "thesis_priority_band": priority_state.get("effective_priority_band") if priority_state else None,
            "thesis_autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
        },
        "strictness_profile": strictness,
        "human_review_prompt": {
            "question": "Should this descendant batch proceed into the next bounded evidence loop?",
            "strictness_level": strictness["level"],
            "approve_if": strictness["approve_if"],
            "reject_if": strictness["reject_if"],
        },
        "decision": None,
        "decision_note": None,
        "reviewed_at": None,
        "reviewer": None,
        "consumed_by_evidence_loop": False,
        "evidence_loop_id": None,
        "replacement_created": False,
        "replacement_experiment_batch_id": None,
        "replacement_checkpoint_id": None,
    }
    return _write_checkpoint(payload)


def review_human_review_checkpoint(
    checkpoint_id: str,
    *,
    decision: str,
    reviewer: str = "human",
    note: str | None = None,
) -> Path:
    if decision not in {"approve", "reject"}:
        raise ValueError("decision must be approve or reject")
    obj = load_human_review_checkpoint(checkpoint_id)
    obj["decision"] = decision
    obj["status"] = "approved" if decision == "approve" else "rejected"
    obj["reviewer"] = reviewer
    obj["decision_note"] = note or ""
    obj["reviewed_at"] = _now_iso()
    return _write_checkpoint(obj)


def mark_checkpoint_consumed(checkpoint_id: str, evidence_loop_id: str) -> Path:
    obj = load_human_review_checkpoint(checkpoint_id)
    obj["consumed_by_evidence_loop"] = True
    obj["evidence_loop_id"] = evidence_loop_id
    return _write_checkpoint(obj)


def mark_checkpoint_replaced(
    checkpoint_id: str,
    *,
    replacement_experiment_batch_id: str,
    replacement_checkpoint_id: str,
) -> Path:
    obj = load_human_review_checkpoint(checkpoint_id)
    obj["replacement_created"] = True
    obj["replacement_experiment_batch_id"] = replacement_experiment_batch_id
    obj["replacement_checkpoint_id"] = replacement_checkpoint_id
    return _write_checkpoint(obj)
