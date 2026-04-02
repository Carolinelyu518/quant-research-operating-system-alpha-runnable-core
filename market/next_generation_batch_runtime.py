#!/usr/bin/env python3
"""Compile the next bounded descendant batch from truth-loop feedback."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.context_digest_runtime import write_context_digest
from market.council_scorecard_runtime import load_council_scorecard
from market.experiment_batch_runtime import create_experiment_batch, load_experiment_batch
from market.operator_scorecard_runtime import load_operator_scorecard
from market.refinement_compiler import compile_experiment_batch_from_alpha_ir
from market.retro_packet_runtime import load_retro_packet
from market.selection_round_runtime import load_selection_round
from market.thesis_priority_support import priority_state_entry_for_alpha
from market.workcell_harness_runtime import record_workcell_session


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "next_generation_batch"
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


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(record_id: str) -> Path:
    return OBJECTS_DIR / f"{record_id}.json"


def _history_path(record_id: str, generation: int) -> Path:
    return HISTORY_DIR / f"{record_id}.g{generation}.json"


def _registry_path(record_id: str) -> Path:
    return REGISTRY_DIR / f"{record_id}.registry.json"


def _latest_round_id(alpha_id: str) -> str:
    selection_objects = ROOT / "market" / "runtime" / "selection_round" / "objects"
    matches: List[Dict[str, Any]] = []
    for path in selection_objects.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            matches.append(payload)
    if not matches:
        raise FileNotFoundError(f"No selection round found for {alpha_id}")
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]["selection_round_id"]


def _latest_batch_id(alpha_id: str) -> str:
    matches: List[Dict[str, Any]] = []
    for path in EXPERIMENT_BATCH_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            matches.append(payload)
    if not matches:
        raise FileNotFoundError(f"No experiment batch found for {alpha_id}")
    matches.sort(key=lambda item: item.get("status") == "ready_for_cloud_compute", reverse=True)
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]["experiment_batch_id"]


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _next_generation(alpha_id: str) -> int:
    rounds = []
    for path in (ROOT / "market" / "runtime" / "selection_round" / "objects").glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            rounds.append(int(payload.get("generation", 0)))
    return max(rounds) + 1 if rounds else 2


def _top_operator_ids(operator_scorecard: Dict[str, Any], limit: int = 8) -> List[str]:
    ranked = sorted(
        operator_scorecard.get("operators", []),
        key=lambda item: item.get("rolling_weight", item.get("current_weight", 0.0)),
        reverse=True,
    )
    return [entry.get("operator_id") for entry in ranked[:limit] if entry.get("operator_id")]


def _expansion_profile(priority_state: Dict[str, Any] | None) -> Dict[str, Any]:
    if not priority_state:
        return {
            "profile": "default",
            "max_guidance_features": 8,
            "max_guidance_gates": 8,
            "max_state_feature_families": 4,
            "reason": "no thesis priority state present",
        }

    policy = priority_state.get("autospawn_policy")
    band = priority_state.get("effective_priority_band")
    if policy == "allow" and band == "high":
        return {
            "profile": "full",
            "max_guidance_features": 8,
            "max_guidance_gates": 8,
            "max_state_feature_families": 4,
            "reason": "high-priority thesis can widen within the normal bounded next-generation budget",
        }
    if policy == "throttle":
        return {
            "profile": "throttled",
            "max_guidance_features": 2,
            "max_guidance_gates": 2,
            "max_state_feature_families": 1,
            "reason": "throttled thesis should tighten around the best guidance operators rather than widening the search frontier",
        }
    if policy == "manual_only":
        return {
            "profile": "manual_only",
            "max_guidance_features": 0,
            "max_guidance_gates": 0,
            "max_state_feature_families": 0,
            "reason": "manual-only thesis should preserve only protective carry-forward changes unless a human explicitly widens scope",
        }
    if policy == "block":
        return {
            "profile": "blocked",
            "max_guidance_features": 0,
            "max_guidance_gates": 0,
            "max_state_feature_families": 0,
            "reason": "blocked thesis should not widen further through automatic generation compile",
        }
    return {
        "profile": "bounded",
        "max_guidance_features": 3,
        "max_guidance_gates": 3,
        "max_state_feature_families": 1,
        "reason": "non-high-priority thesis should stay bounded even when a next generation is compiled",
    }


def build_next_generation_batch(alpha_id: str) -> Dict[str, Any]:
    base_batch = compile_experiment_batch_from_alpha_ir(alpha_id)
    latest_batch = load_experiment_batch(_latest_batch_id(alpha_id))
    selection_round = load_selection_round(_latest_round_id(alpha_id))
    operator_scorecard = load_operator_scorecard(f"operator-scorecard-{alpha_id}")
    council_scorecard = load_council_scorecard(f"council-scorecard-{alpha_id}")
    retro = load_retro_packet(f"retro-{alpha_id}")
    priority_state = priority_state_entry_for_alpha(alpha_id)
    expansion_profile = _expansion_profile(priority_state)

    generation = _next_generation(alpha_id)
    new_batch = dict(base_batch)
    new_batch["experiment_batch_id"] = f"{base_batch['experiment_batch_id']}-g{generation}"
    new_batch["created_at"] = _now_iso()
    new_batch["status"] = "ready_for_cloud_compute"
    new_batch["runtime_profile"] = {
        **base_batch.get("runtime_profile", {}),
        "generation_mode": "truth_guided_next_generation",
    }
    new_batch["source_refs"] = {
        "parent_experiment_batch_id": latest_batch["experiment_batch_id"],
        "selection_round_id": selection_round["selection_round_id"],
        "operator_scorecard_id": operator_scorecard["operator_scorecard_id"],
        "council_scorecard_id": council_scorecard["council_scorecard_id"],
        "retro_packet_id": retro["retro_packet_id"],
    }

    top_ops = _top_operator_ids(operator_scorecard)
    top_roles = council_scorecard.get("top_weighted_roles", [])
    feature_space = list(new_batch.get("search_definition", {}).get("feature_search_space", []))
    gating_rules = list(new_batch.get("state_modeling", {}).get("gating_rules", []))
    priority_hints = list(new_batch.get("search_definition", {}).get("priority_hints", []))
    skeptic_constraints = list(new_batch.get("constraints", {}).get("skeptic_constraints", []))
    required_metrics = list(new_batch.get("qualification_targets", {}).get("required_metrics", []))
    added_features: List[str] = []
    added_gates: List[str] = []
    added_state_families: List[str] = []

    for operator_id in top_ops:
        if operator_id.startswith("guidance_feature::"):
            feature = operator_id.split("::", 1)[1]
            if (
                feature not in feature_space
                and len(added_features) < expansion_profile["max_guidance_features"]
            ):
                feature_space.append(feature)
                added_features.append(feature)
        elif operator_id.startswith("guidance_gate::"):
            gate = operator_id.split("::", 1)[1]
            if (
                gate not in gating_rules
                and len(added_gates) < expansion_profile["max_guidance_gates"]
            ):
                gating_rules.append(gate)
                added_gates.append(gate)
        elif operator_id.startswith("state_feature_family::"):
            family = operator_id.split("::", 1)[1]
            families = list(new_batch.get("state_modeling", {}).get("state_feature_families", []))
            if (
                family not in families
                and len(added_state_families) < expansion_profile["max_state_feature_families"]
            ):
                families.append(family)
                added_state_families.append(family)
                new_batch["state_modeling"]["state_feature_families"] = families

    watchpoints = retro.get("retrospective", {}).get("watchpoints", [])
    if any("weekend" in item.lower() for item in watchpoints):
        gating_rules.append("weekend_suppression_or_threshold_raise")
        feature_space.append("weekend_liquidity_guardrail_feature")
        skeptic_constraints.append(
            "Second-generation guardrail: suppress or resize weekend entries unless cross-venue consensus and aftermath confirmation remain strong."
        )
    if any("single-venue" in item.lower() for item in retro.get("retrospective", {}).get("what_failed", [])):
        feature_space.append("single_venue_dislocation_filter")
        required_metrics.append("single_venue_artifact_penalty")
        skeptic_constraints.append(
            "Second-generation guardrail: penalize any edge concentration that depends on a single venue funding print."
        )
    if any("event-adjacent" in item.lower() for item in watchpoints):
        required_metrics.append("event_adjacent_fragility_penalty")

    priority_hints.extend(
        [
            f"Next-generation compile from {selection_round['selection_round_id']}: raise budget toward top weighted operators first.",
            f"Council pressure remains led by: {', '.join(top_roles[:3])}.",
            "Keep this generation bounded: reinforce cross-venue dislocation realism and regime-specific guardrails before widening model family space.",
        ]
    )
    if priority_state:
        priority_hints.append(
            f"Thesis priority state {priority_state['thesis_priority_state_id']}: {priority_state.get('effective_priority_band')}/{priority_state.get('autospawn_policy')}."
        )
        priority_hints.append(f"Expansion profile: {expansion_profile['reason']}")
        skeptic_constraints.append(
            f"Priority-state guardrail: {expansion_profile['reason']}"
        )

    new_batch["search_definition"]["feature_search_space"] = _dedupe(feature_space)
    new_batch["state_modeling"]["gating_rules"] = _dedupe(gating_rules)
    new_batch["search_definition"]["priority_hints"] = _dedupe(priority_hints)
    new_batch["constraints"]["skeptic_constraints"] = _dedupe(skeptic_constraints)
    new_batch["qualification_targets"]["required_metrics"] = _dedupe(required_metrics)
    new_batch["generation_context"] = {
        "generation": generation,
        "top_operator_ids": top_ops,
        "top_council_roles": top_roles[:5],
        "selection_population_size": selection_round.get("population_size"),
        "truth_basis": "selection_round + operator_scorecard + council_scorecard + retro_packet",
        "thesis_priority_state": {
            "thesis_priority_state_id": priority_state.get("thesis_priority_state_id") if priority_state else None,
            "effective_priority_band": priority_state.get("effective_priority_band") if priority_state else None,
            "autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
            "compute_budget_units": priority_state.get("compute_budget_units") if priority_state else None,
            "expansion_profile": expansion_profile["profile"],
            "expansion_reason": expansion_profile["reason"],
        },
        "generation_additions": {
            "guidance_features_added": added_features,
            "guidance_gates_added": added_gates,
            "state_feature_families_added": added_state_families,
        },
    }
    return new_batch


def compile_next_generation_batch(alpha_id: str) -> Path:
    ensure_runtime_layout()
    batch = build_next_generation_batch(alpha_id)
    batch_path = create_experiment_batch(batch)

    record = {
        "next_generation_batch_id": f"next-generation-batch-{alpha_id}-g{batch['generation_context']['generation']}",
        "created_at": _now_iso(),
        "status": "completed",
        "alpha_id": alpha_id,
        "experiment_batch_id": batch["experiment_batch_id"],
        "experiment_batch_path": str(batch_path),
        "source_refs": batch["source_refs"],
        "generation_context": batch["generation_context"],
        "delta_summary": {
            "feature_search_space_size": len(batch["search_definition"]["feature_search_space"]),
            "gating_rule_count": len(batch["state_modeling"]["gating_rules"]),
            "skeptic_constraint_count": len(batch["constraints"]["skeptic_constraints"]),
            "required_metric_count": len(batch["qualification_targets"]["required_metrics"]),
            "expansion_profile": batch["generation_context"]["thesis_priority_state"]["expansion_profile"],
        },
    }
    record_id = record["next_generation_batch_id"]
    _write_json(_object_path(record_id), record)
    _write_json(_history_path(record_id, batch["generation_context"]["generation"]), record)
    _write_json(_registry_path(record_id), record)

    context_digest_path = write_context_digest(alpha_id)
    record_workcell_session(
        alpha_id,
        objective="compile the next bounded generation from truth-loop score pressure",
        note="Compiled next-generation experiment batch from selection, operator, council, and retro truth objects.",
        next_action="Run a real or simulated compute/evidence loop on this descendant batch before considering any promotion.",
        touched_object_refs=[
            batch["experiment_batch_id"],
            batch["source_refs"]["selection_round_id"],
            batch["source_refs"]["operator_scorecard_id"],
            batch["source_refs"]["council_scorecard_id"],
        ],
        touched_files=[str(batch_path), str(context_digest_path)],
    )
    return batch_path
