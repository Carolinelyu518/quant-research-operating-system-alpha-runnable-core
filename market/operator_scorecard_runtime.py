#!/usr/bin/env python3
"""Bootstrap operator scorecard runtime for the search kernel."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.retro_packet_runtime import load_retro_packet
from market.search_guidance_runtime import load_search_guidance
from market.selection_round_runtime import load_selection_round


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "operator_scorecard"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
SELECTION_ROUND_OBJECTS_DIR = ROOT / "market" / "runtime" / "selection_round" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(scorecard_id: str) -> Path:
    return OBJECTS_DIR / f"{scorecard_id}.json"


def _registry_path(scorecard_id: str) -> Path:
    return REGISTRY_DIR / f"{scorecard_id}.registry.json"


def _history_path(scorecard_id: str, generation: int) -> Path:
    return HISTORY_DIR / f"{scorecard_id}.g{generation}.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _safe_load_existing_scorecard(scorecard_id: str) -> Dict[str, Any] | None:
    path = _object_path(scorecard_id)
    if not path.exists():
        return None
    return _read_json(path)


def _write_scorecard(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    scorecard_id = obj["operator_scorecard_id"]
    generation = int(obj.get("generation", 1))
    _object_path(scorecard_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(scorecard_id, generation).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "operator_scorecard_id": scorecard_id,
        "alpha_id": obj.get("alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "generation": obj.get("generation"),
        "top_weighted_operators": [
            entry["operator_id"]
            for entry in sorted(
                obj.get("operators", []),
                key=lambda item: item.get("current_weight", 0.0),
                reverse=True,
            )[:5]
        ],
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }
    _registry_path(scorecard_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def _latest_selection_round_id(alpha_id: str) -> str:
    if not SELECTION_ROUND_OBJECTS_DIR.exists():
        raise FileNotFoundError("No selection_round runtime objects found")
    rounds: List[Dict[str, Any]] = []
    for path in SELECTION_ROUND_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            rounds.append(payload)
    if not rounds:
        raise FileNotFoundError(f"No selection_round found for alpha_id {alpha_id}")
    rounds = sorted(rounds, key=lambda item: item.get("created_at", ""), reverse=True)
    return rounds[0]["selection_round_id"]


def _round3(value: float) -> float:
    return round(max(0.0, min(2.0, value)), 3)


def _candidate_lookup(selection_round: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        entry["candidate_id"]: entry
        for entry in selection_round.get("evaluated_candidates", [])
    }


def _operator_entry(
    *,
    operator_id: str,
    role: str,
    survival_rate: float,
    falsification_rate: float,
    current_weight: float,
    notes: str,
) -> Dict[str, Any]:
    return {
        "operator_id": operator_id,
        "role": role,
        "survival_rate": _round3(survival_rate),
        "falsification_rate": _round3(falsification_rate),
        "current_weight": _round3(current_weight),
        "notes": notes,
    }


def _apply_accumulation(
    *,
    scorecard_id: str,
    entries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    previous = _safe_load_existing_scorecard(scorecard_id)
    previous_entries = {
        entry["operator_id"]: entry for entry in (previous or {}).get("operators", [])
    }
    previous_top = set((previous or {}).get("top_weighted_operators", []))

    for entry in entries:
        prior = previous_entries.get(entry["operator_id"])
        previous_weight = prior.get("rolling_weight", prior.get("current_weight")) if prior else None
        current_weight = float(entry.get("current_weight", 0.0))
        rolling_weight = current_weight if previous_weight is None else _round3(0.65 * float(previous_weight) + 0.35 * current_weight)
        if previous_weight is None:
            trend = "new"
        elif current_weight > float(previous_weight) + 0.01:
            trend = "up"
        elif current_weight < float(previous_weight) - 0.01:
            trend = "down"
        else:
            trend = "flat"
        entry["previous_weight"] = _round3(float(previous_weight)) if previous_weight is not None else None
        entry["rolling_weight"] = rolling_weight
        entry["trend"] = trend
        entry["was_top_weighted_last_round"] = entry["operator_id"] in previous_top

    ranked = sorted(entries, key=lambda item: item.get("rolling_weight", item.get("current_weight", 0.0)), reverse=True)
    rounds_observed = int((previous or {}).get("accumulation", {}).get("rounds_observed", 0)) + 1
    return {
        "entries": ranked,
        "top_weighted": [entry["operator_id"] for entry in ranked[:5]],
        "accumulation": {
            "rounds_observed": rounds_observed,
            "previous_scorecard_id": (previous or {}).get("operator_scorecard_id"),
            "rolling_policy": "ema_0.35_current_0.65_previous",
        },
    }


def _positive_weight(
    *,
    survival_rate: float,
    falsification_rate: float,
    ecology_priority: str,
    crowding_watchpoint: bool,
    guidance_average_value: float = 0.0,
) -> float:
    weight = 1.0 + 0.35 * survival_rate - 0.20 * falsification_rate
    if ecology_priority == "high":
        weight += 0.10
    if crowding_watchpoint:
        weight += 0.05
    weight += min(max(guidance_average_value, 0.0), 1.0) * 0.15
    return weight


def _negative_weight(*, survival_rate: float, falsification_rate: float) -> float:
    return 0.55 + 0.15 * survival_rate - 0.35 * falsification_rate


def _safe_load_search_guidance(guidance_id: str | None) -> Dict[str, Any] | None:
    if not guidance_id:
        return None
    guidance_path = Path(str(guidance_id))
    if guidance_path.suffix == ".json" and guidance_path.exists():
        return _read_json(guidance_path)
    try:
        return load_search_guidance(guidance_id)
    except FileNotFoundError:
        return None


def build_operator_scorecard(
    *,
    alpha_id: str,
    selection_round_id: str | None = None,
) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    retro = load_retro_packet(f"retro-{alpha_id}")
    selection_round = load_selection_round(selection_round_id or _latest_selection_round_id(alpha_id))
    candidate_map = _candidate_lookup(selection_round)
    ecology_priority = alpha_obj.get("context", {}).get("ecology_priority", "normal")
    crowding_watchpoint = any(
        "crowding" in item.lower()
        for item in retro.get("retrospective", {}).get("watchpoints", [])
    )

    elite_ids = set(selection_round.get("elite_survivors", []))
    diversity_ids = set(selection_round.get("diversity_survivors", []))
    rejected = selection_round.get("rejected_candidates", [])
    population_size = max(int(selection_round.get("population_size", 0)), 1)

    operator_entries: List[Dict[str, Any]] = []
    added = set()

    for candidate_id in list(elite_ids) + list(diversity_ids):
        candidate = candidate_map.get(candidate_id)
        if not candidate:
            continue
        signature = candidate.get("selection_signature", {})
        verdict_ok = 1.0 if candidate.get("verdict_status") == "promote_to_assetization_ready" else 0.0
        score_vector = candidate.get("score_vector", {})
        guidance_average_value = float(score_vector.get("guidance_average_value") or 0.0)
        falsification_rate = (
            float(score_vector.get("soft_failure_count", 0)) + float(score_vector.get("watchpoint_count", 0)) * 0.5
        ) / max(1.0, float(score_vector.get("soft_failure_count", 0)) + float(score_vector.get("watchpoint_count", 0)) + 1.0)
        survival_rate = verdict_ok
        search_guidance = _safe_load_search_guidance(candidate.get("search_guidance_id"))

        positive_specs = [
            (
                f"candidate_family::{signature.get('candidate_family')}",
                "candidate_family_operator",
                f"candidate family {signature.get('candidate_family')} produced a surviving descendant under qualification truth",
            ),
            (
                f"label_family::{signature.get('label_family')}",
                "label_family_operator",
                f"label family {signature.get('label_family')} remained viable under cost realism and ecology-aware selection",
            ),
            (
                f"model_family::{signature.get('model_family')}",
                "model_family_operator",
                f"model family {signature.get('model_family')} survived the gate for this framing-aware thesis",
            ),
            (
                f"portfolio_logic::{alpha_obj.get('modeling', {}).get('portfolio_logic')}",
                "portfolio_logic_operator",
                f"portfolio logic {alpha_obj.get('modeling', {}).get('portfolio_logic')} supported a qualifying candidate",
            ),
        ]

        for state_family in signature.get("state_feature_families", []):
            positive_specs.append(
                (
                    f"state_feature_family::{state_family}",
                    "state_feature_family_operator",
                    f"state feature family {state_family} contributed to a survivor while ecology-aware gating stayed active",
                )
            )

        for target_state in signature.get("target_states", []):
            positive_specs.append(
                (
                    f"target_state::{target_state}",
                    "state_gate_operator",
                    f"target state {target_state} remained part of a surviving ecology-aware candidate",
                )
            )

        if any("ecology-aware state modeling active" == note for note in candidate.get("survival_notes", [])):
            positive_specs.append(
                (
                    "mutation_operator::ecology_state_filter_mutator",
                    "refinement_operator",
                    "ecology-aware state filtering survived selection and should keep budget",
                )
            )

        for operator_id, role, notes in positive_specs:
            if not operator_id or operator_id in added:
                continue
            added.add(operator_id)
            operator_entries.append(
                _operator_entry(
                    operator_id=operator_id,
                    role=role,
                    survival_rate=survival_rate,
                    falsification_rate=falsification_rate,
                    current_weight=_positive_weight(
                        survival_rate=survival_rate,
                        falsification_rate=falsification_rate,
                        ecology_priority=ecology_priority,
                        crowding_watchpoint=crowding_watchpoint,
                        guidance_average_value=guidance_average_value,
                    ),
                    notes=notes,
                )
            )

        if search_guidance and score_vector.get("guidance_positive"):
            for feature_bias in search_guidance.get("search_bias", {}).get("feature_biases", []):
                operator_id = f"guidance_feature::{feature_bias}"
                if operator_id in added:
                    continue
                added.add(operator_id)
                operator_entries.append(
                    _operator_entry(
                        operator_id=operator_id,
                        role="guidance_operator",
                        survival_rate=survival_rate,
                        falsification_rate=falsification_rate,
                        current_weight=_positive_weight(
                            survival_rate=survival_rate,
                            falsification_rate=falsification_rate,
                            ecology_priority=ecology_priority,
                            crowding_watchpoint=crowding_watchpoint,
                            guidance_average_value=guidance_average_value,
                        ) + 0.03,
                        notes=f"guidance feature {feature_bias} contributed to a survivor with measured positive ecology value",
                    )
                )
            for gating_rule in search_guidance.get("state_modeling_guidance", {}).get("gating_rules", []):
                operator_id = f"guidance_gate::{gating_rule}"
                if operator_id in added:
                    continue
                added.add(operator_id)
                operator_entries.append(
                    _operator_entry(
                        operator_id=operator_id,
                        role="guidance_operator",
                        survival_rate=survival_rate,
                        falsification_rate=falsification_rate,
                        current_weight=_positive_weight(
                            survival_rate=survival_rate,
                            falsification_rate=falsification_rate,
                            ecology_priority=ecology_priority,
                            crowding_watchpoint=crowding_watchpoint,
                            guidance_average_value=guidance_average_value,
                        ) + 0.03,
                        notes=f"guidance gate {gating_rule} earned positive measured contribution and should keep search budget",
                    )
                )

    if rejected:
        for rejected_entry in rejected:
            reason = str(rejected_entry.get("reason", "")).lower()
            if "crowd" in reason or "continuation" in reason or "reactive" in reason:
                operator_id = "label_family::breakout_chase_continuation"
                if operator_id not in added:
                    added.add(operator_id)
                    operator_entries.append(
                        _operator_entry(
                            operator_id=operator_id,
                            role="label_family_operator",
                            survival_rate=0.0,
                            falsification_rate=0.85,
                            current_weight=_negative_weight(survival_rate=0.0, falsification_rate=0.85),
                            notes="continuation-style breakout labels look too close to crowded reactive behavior and should be downweighted",
                        )
                    )

    repeated_patterns = retro.get("retrospective", {}).get("what_failed", []) + retro.get("learning_candidates", [])
    joined_patterns = " ".join(repeated_patterns).lower()
    if "naive continuation" in joined_patterns or "breakout" in joined_patterns:
        operator_id = "mutation_operator::naive_continuation_mutator"
        if operator_id not in added:
            added.add(operator_id)
            operator_entries.append(
                _operator_entry(
                    operator_id=operator_id,
                    role="refinement_operator",
                    survival_rate=0.0,
                    falsification_rate=0.9,
                    current_weight=_negative_weight(survival_rate=0.0, falsification_rate=0.9),
                    notes="naive continuation variants are explicitly weaker than post-harvest recovery under the current retro findings",
                )
            )

    if "post-harvest" in joined_patterns:
        operator_id = "mutation_operator::post_harvest_recovery_mutator"
        if operator_id not in added:
            added.add(operator_id)
            operator_entries.append(
                _operator_entry(
                    operator_id=operator_id,
                    role="refinement_operator",
                    survival_rate=max(1.0 / population_size, 0.5),
                    falsification_rate=0.15,
                    current_weight=_positive_weight(
                        survival_rate=max(1.0 / population_size, 0.5),
                        falsification_rate=0.15,
                        ecology_priority=ecology_priority,
                        crowding_watchpoint=crowding_watchpoint,
                        guidance_average_value=0.65,
                    ),
                    notes="post-harvest recovery is explicitly favored by the current retro and should gain search weight",
                )
            )

    accumulated = _apply_accumulation(
        scorecard_id=f"operator-scorecard-{alpha_id}",
        entries=operator_entries,
    )
    top_weighted = accumulated["top_weighted"]

    return {
        "operator_scorecard_id": f"operator-scorecard-{alpha_id}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_updated_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "alpha_id": alpha_id,
        "thesis_id": alpha_obj.get("thesis_id"),
        "campaign_id": alpha_obj.get("campaign_id"),
        "generation": selection_round.get("generation"),
        "source_selection_round_id": selection_round.get("selection_round_id"),
        "retro_packet_id": retro.get("retro_packet_id"),
        "operators": accumulated["entries"],
        "top_weighted_operators": top_weighted,
        "accumulation": accumulated["accumulation"],
        "recommended_reweighting": {
            "increase_budget_for": top_weighted,
            "maintain_with_watchpoints": [
                entry["operator_id"]
                for entry in accumulated["entries"]
                if 0.95 <= entry["rolling_weight"] < 1.20
            ],
            "downweight_next_round": [
                entry["operator_id"]
                for entry in accumulated["entries"]
                if entry["rolling_weight"] < 0.80
            ],
        },
        "notes": [
            "This scorecard is bootstrap-level: it derives operator pressure from one selection round plus one retro packet.",
            "Its job is to begin shifting search budget toward survivor-producing ecology-aware operators.",
            "Positive guidance contribution is now allowed to reinforce guidance-derived feature and gate operators."
        ],
        "linked_rulebook_id": selection_round.get("linked_rulebook_id")
        or alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or alpha_obj.get("context", {}).get("rulebook_id"),
    }


def create_operator_scorecard(
    *,
    alpha_id: str,
    selection_round_id: str | None = None,
) -> Path:
    obj = build_operator_scorecard(alpha_id=alpha_id, selection_round_id=selection_round_id)
    _write_scorecard(obj)
    return _object_path(obj["operator_scorecard_id"])


def load_operator_scorecard(scorecard_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(scorecard_id)
    if not path.exists():
        raise FileNotFoundError(f"Operator scorecard not found: {path}")
    return _read_json(path)
