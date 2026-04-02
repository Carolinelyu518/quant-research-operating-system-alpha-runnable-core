#!/usr/bin/env python3
"""Bootstrap selection-round runtime for the search kernel."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.candidate_population_runtime import load_candidate_population
from market.experiment_batch_runtime import load_experiment_batch
from market.qualification_packet_runtime import load_qualification_packet
from market.qualification_verdict_runtime import (
    candidate_verdict_id_for_packet,
    canonical_verdict_id_for_alpha,
    load_qualification_verdict,
)


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "selection_round"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
QUAL_PACKET_OBJECTS_DIR = ROOT / "market" / "runtime" / "qualification_packet" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(selection_round_id: str) -> Path:
    return OBJECTS_DIR / f"{selection_round_id}.json"


def _registry_path(selection_round_id: str) -> Path:
    return REGISTRY_DIR / f"{selection_round_id}.registry.json"


def _history_path(selection_round_id: str, generation: int) -> Path:
    return HISTORY_DIR / f"{selection_round_id}.g{generation}.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _project_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "selection_round_id": obj["selection_round_id"],
        "alpha_id": obj.get("alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "source_population_id": obj.get("source_population_id"),
        "generation": obj.get("generation"),
        "population_size": obj.get("population_size"),
        "elite_survivor_count": len(obj.get("elite_survivors", [])),
        "diversity_survivor_count": len(obj.get("diversity_survivors", [])),
        "rejected_count": len(obj.get("rejected_candidates", [])),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_selection_round(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    round_id = obj["selection_round_id"]
    generation = int(obj.get("generation", 1))
    _object_path(round_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(round_id, generation).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _registry_path(round_id).write_text(
        json.dumps(_project_registry_record(obj), indent=2), encoding="utf-8"
    )


def _latest_packet_ids_for_alpha(alpha_id: str) -> List[str]:
    if not QUAL_PACKET_OBJECTS_DIR.exists():
        raise FileNotFoundError("No qualification_packet runtime objects found")
    packets: List[Dict[str, Any]] = []
    for path in QUAL_PACKET_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            packets.append(payload)
    if not packets:
        raise FileNotFoundError(f"No qualification packets found for alpha_id {alpha_id}")
    packets = sorted(packets, key=lambda item: item.get("created_at", ""), reverse=True)
    return [packets[0]["qualification_packet_id"]]


def _next_generation(alpha_id: str) -> int:
    ensure_runtime_layout()
    generations: List[int] = []
    for path in OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            generations.append(int(payload.get("generation", 0)))
    return (max(generations) + 1) if generations else 1


def _candidate_from_packet(packet_id: str) -> Dict[str, Any]:
    packet = load_qualification_packet(packet_id)
    verdict_id = candidate_verdict_id_for_packet(packet["qualification_packet_id"])
    try:
        verdict = load_qualification_verdict(verdict_id)
    except FileNotFoundError:
        verdict = load_qualification_verdict(canonical_verdict_id_for_alpha(packet["alpha_id"]))
    batch = load_experiment_batch(packet["experiment_batch_id"])
    alpha_obj = load_alpha_ir(packet["alpha_id"])

    metrics = packet.get("evidence_summary", {})
    offline = metrics.get("offline_research", {})
    oos = metrics.get("out_of_sample", {})
    execution = metrics.get("execution", {})
    guidance = metrics.get("guidance_effectiveness", {})
    falsification = packet.get("falsification_results", {})

    candidate_id = f"cand-{packet['experiment_batch_id']}"
    state_modeling = batch.get("state_modeling", {})
    state_family = tuple(state_modeling.get("state_feature_families", []))
    candidate = {
        "candidate_id": candidate_id,
        "alpha_id": packet["alpha_id"],
        "experiment_batch_id": packet["experiment_batch_id"],
        "qualification_packet_id": packet["qualification_packet_id"],
        "qualification_verdict_id": verdict["qualification_verdict_id"],
        "qualification_verdict_scope": verdict.get("verdict_scope", "legacy_alpha"),
        "verdict_status": verdict["status"],
        "selection_signature": {
            "model_family": alpha_obj.get("modeling", {}).get("model_family"),
            "label_family": alpha_obj.get("search_definition", {}).get("label_family"),
            "candidate_family": alpha_obj.get("search_definition", {}).get("candidate_family"),
            "state_feature_families": list(state_family),
            "target_states": state_modeling.get("target_states", []),
            "guidance_gating_rules": guidance.get("gating_rules_tested", []),
        },
        "search_guidance_id": batch.get("search_guidance_ref") or guidance.get("source_search_guidance_id"),
        "score_vector": {
            "net_information_ratio": offline.get("net_information_ratio"),
            "oos_information_ratio": oos.get("oos_information_ratio"),
            "cost_adjusted_alpha": execution.get("cost_adjusted_alpha"),
            "slippage_stress_survives": execution.get("slippage_stress_survives"),
            "guidance_positive": guidance.get("assessment") == "positive",
            "guidance_average_value": guidance.get("average_value"),
            "guidance_gating_rule_count": len(guidance.get("gating_rules_tested", [])),
            "soft_failure_count": len(falsification.get("soft_failures", [])),
            "hard_failure_count": len(falsification.get("failed_hard_checks", [])),
            "watchpoint_count": len(falsification.get("remaining_watchpoints", [])),
        },
        "survival_notes": [],
    }
    if verdict["status"] == "promote_to_assetization_ready":
        candidate["survival_notes"].append("survived qualification gate")
    if state_modeling.get("enabled"):
        candidate["survival_notes"].append("ecology-aware state modeling active")
    if guidance.get("assessment") == "positive":
        candidate["survival_notes"].append("guidance-backed ecology filters measured positive")
    return candidate


def _sort_key(candidate: Dict[str, Any]) -> tuple:
    scores = candidate.get("score_vector", {})
    promoted = 1 if candidate.get("verdict_status") == "promote_to_assetization_ready" else 0
    cost_ok = 1 if scores.get("cost_adjusted_alpha") else 0
    slip_ok = 1 if scores.get("slippage_stress_survives") else 0
    guidance_ok = 1 if scores.get("guidance_positive") else 0
    guidance_value = float(scores.get("guidance_average_value") or 0.0)
    oos = float(scores.get("oos_information_ratio") or 0.0)
    ir = float(scores.get("net_information_ratio") or 0.0)
    soft_failures = -int(scores.get("soft_failure_count") or 0)
    watchpoints = -int(scores.get("watchpoint_count") or 0)
    return (promoted, cost_ok, slip_ok, guidance_ok, guidance_value, oos, ir, soft_failures, watchpoints)


def build_selection_round(
    *,
    alpha_id: str,
    qualification_packet_ids: List[str] | None = None,
    population_id: str | None = None,
) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    source_population_id = None
    if population_id:
        population = load_candidate_population(population_id)
        packet_ids = list(population.get("member_qualification_packet_ids", []))
        source_population_id = population.get("candidate_population_id")
    else:
        packet_ids = qualification_packet_ids or _latest_packet_ids_for_alpha(alpha_id)
    candidates = [_candidate_from_packet(packet_id) for packet_id in packet_ids]
    ordered = sorted(candidates, key=_sort_key, reverse=True)
    generation = _next_generation(alpha_id)
    guidance_positive_count = sum(
        1 for candidate in ordered if candidate.get("score_vector", {}).get("guidance_positive")
    )

    elite_survivors: List[str] = []
    diversity_survivors: List[str] = []
    rejected_candidates: List[Dict[str, Any]] = []
    survivor_signatures = set()

    for candidate in ordered:
        candidate_id = candidate["candidate_id"]
        signature = tuple(candidate["selection_signature"].get("state_feature_families", []))
        verdict_status = candidate["verdict_status"]
        hard_failures = candidate["score_vector"].get("hard_failure_count", 0)

        if verdict_status == "promote_to_assetization_ready" and hard_failures == 0:
            if not elite_survivors:
                elite_survivors.append(candidate_id)
                survivor_signatures.add(signature)
            elif signature not in survivor_signatures:
                diversity_survivors.append(candidate_id)
                survivor_signatures.add(signature)
            else:
                rejected_candidates.append(
                    {
                        "candidate_id": candidate_id,
                        "reason": "survived individually but did not add enough diversity beyond stronger survivors",
                    }
                )
        else:
            reason = "failed qualification gate"
            if hard_failures:
                reason = "hard falsification checks failed"
            elif verdict_status == "rerun_with_constraints":
                reason = "needs rerun with tighter constraints"
            rejected_candidates.append({"candidate_id": candidate_id, "reason": reason})

    if not elite_survivors and ordered:
        best = ordered[0]["candidate_id"]
        rejected_candidates = [entry for entry in rejected_candidates if entry["candidate_id"] != best]
        diversity_survivors.append(best)

    selection_pressure_notes = [
        "favor candidates that survive qualification while preserving crowding-aware and harvest-aware gating",
        "penalize branches that look tradable only before realistic slippage or ecology drift is applied",
    ]

    if alpha_obj.get("context", {}).get("ecology_priority") == "high":
        selection_pressure_notes.append(
            "when ecology priority is high, prefer candidates that avoid crowded prey behavior and survive post-harvest conditions"
        )
    if guidance_positive_count:
        selection_pressure_notes.append(
            "positive measured guidance contribution should break ties in favor of guidance-backed ecology branches"
        )

    return {
        "selection_round_id": f"selection-round-{alpha_id}-g{generation}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "alpha_id": alpha_id,
        "thesis_id": alpha_obj.get("thesis_id"),
        "campaign_id": alpha_obj.get("campaign_id"),
        "source_population_id": source_population_id,
        "generation": generation,
        "population_size": len(packet_ids),
        "evaluated_candidates": ordered,
        "elite_survivors": elite_survivors,
        "diversity_survivors": diversity_survivors,
        "rejected_candidates": rejected_candidates,
        "selection_pressure_notes": selection_pressure_notes,
        "truth_basis": {
            "qualification_packet_ids": packet_ids,
            "verdict_basis": "qualification_verdict",
            "ecology_priority": alpha_obj.get("context", {}).get("ecology_priority", "normal"),
            "guidance_positive_count": guidance_positive_count,
            "guidance_feedback_mode": "guidance-aware",
            "population_mode": "candidate_population" if source_population_id else "single_alpha_scope",
        },
        "linked_rulebook_id": alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or alpha_obj.get("context", {}).get("rulebook_id"),
    }


def create_selection_round(
    *,
    alpha_id: str,
    qualification_packet_ids: List[str] | None = None,
    population_id: str | None = None,
) -> Path:
    obj = build_selection_round(
        alpha_id=alpha_id,
        qualification_packet_ids=qualification_packet_ids,
        population_id=population_id,
    )
    _write_selection_round(obj)
    return _object_path(obj["selection_round_id"])


def load_selection_round(selection_round_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(selection_round_id)
    if not path.exists():
        raise FileNotFoundError(f"Selection round not found: {path}")
    return _read_json(path)
