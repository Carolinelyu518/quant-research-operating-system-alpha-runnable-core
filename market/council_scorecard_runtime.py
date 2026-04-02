#!/usr/bin/env python3
"""Minimal council scorecard runtime driven by downstream truth objects."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.allocation_runtime import load_capital_decision
from market.council_runtime import COUNCIL_ROUND_DIR, THESIS_PORTFOLIO_DIR
from market.qualification_verdict_runtime import load_qualification_verdict
from market.retro_packet_runtime import load_retro_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "council_scorecard"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
ROLES_PATH = ROOT / "market" / "councils" / "roles.json"
PHASES_PATH = ROOT / "market" / "councils" / "phase_prompts.json"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(scorecard_id: str) -> Path:
    return OBJECTS_DIR / f"{scorecard_id}.json"


def _registry_path(scorecard_id: str) -> Path:
    return REGISTRY_DIR / f"{scorecard_id}.registry.json"


def _history_path(scorecard_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{scorecard_id}.{market}.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _safe_load_existing_scorecard(scorecard_id: str) -> Dict[str, Any] | None:
    path = _object_path(scorecard_id)
    if not path.exists():
        return None
    return _read_json(path)


def _write_scorecard_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    scorecard_id = obj["council_scorecard_id"]
    _object_path(scorecard_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(scorecard_id, obj.get("market", "unknown")).write_text(
        json.dumps(obj, indent=2), encoding="utf-8"
    )
    registry = {
        "council_scorecard_id": scorecard_id,
        "alpha_id": obj.get("alpha_id"),
        "market": obj.get("market"),
        "thesis_id": obj.get("thesis_id"),
        "qualification_verdict_id": obj.get("qualification_verdict_id"),
        "retro_packet_id": obj.get("retro_packet_id"),
        "top_weighted_roles": [
            entry["role_id"]
            for entry in sorted(
                obj.get("roles", []),
                key=lambda item: item.get("current_weight", 0.0),
                reverse=True,
            )[:5]
        ],
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }
    _registry_path(scorecard_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def _load_roles_index() -> Dict[str, Dict[str, Any]]:
    payload = _read_json(ROLES_PATH)
    return {entry["id"]: entry for entry in payload.get("thesis_formation_council", [])}


def _load_active_council_roles() -> List[str]:
    payload = _read_json(PHASES_PATH)
    thesis_phases = payload.get("thesis_formation_council", {})
    ordered: List[str] = []
    seen = set()
    for phase in thesis_phases.values():
        for role_id in phase.get("speaking_order", []):
            if role_id in seen:
                continue
            seen.add(role_id)
            ordered.append(role_id)
    return ordered


def _latest_matching_council_round(alpha_id: str) -> Dict[str, Any]:
    objects_dir = COUNCIL_ROUND_DIR / "objects"
    candidates: List[Dict[str, Any]] = []
    if not objects_dir.exists():
        raise FileNotFoundError("No council_round runtime objects found")
    for path in objects_dir.glob("*.json"):
        obj = _read_json(path)
        if alpha_id in obj.get("alpha_scope", []):
            candidates.append(obj)
    if not candidates:
        raise FileNotFoundError(f"No council_round found for alpha_id {alpha_id}")
    return sorted(candidates, key=lambda item: item.get("created_at", ""), reverse=True)[0]


def _latest_matching_thesis_portfolio(market: str, thesis_id: str) -> Dict[str, Any]:
    objects_dir = THESIS_PORTFOLIO_DIR / "objects"
    candidates: List[Dict[str, Any]] = []
    if not objects_dir.exists():
        raise FileNotFoundError("No thesis_portfolio runtime objects found")
    for path in objects_dir.glob("*.json"):
        obj = _read_json(path)
        if obj.get("market") != market:
            continue
        thesis_ids = [entry.get("thesis_id") for entry in obj.get("theses", [])]
        if thesis_id in thesis_ids:
            candidates.append(obj)
    if not candidates:
        raise FileNotFoundError(f"No thesis_portfolio found for market={market} thesis_id={thesis_id}")
    return sorted(candidates, key=lambda item: item.get("created_at", ""), reverse=True)[0]


def _safe_load_capital_decision(alpha_id: str) -> Dict[str, Any] | None:
    decision_id = f"capital-decision-{alpha_id}"
    try:
        return load_capital_decision(decision_id)
    except FileNotFoundError:
        return None


def _round3(value: float) -> float:
    return round(max(0.0, min(2.0, value)), 3)


def _apply_accumulation(
    *,
    scorecard_id: str,
    entries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    previous = _safe_load_existing_scorecard(scorecard_id)
    previous_entries = {
        entry["role_id"]: entry for entry in (previous or {}).get("roles", [])
    }
    previous_top = set((previous or {}).get("top_weighted_roles", []))

    for entry in entries:
        prior = previous_entries.get(entry["role_id"])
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
        entry["was_top_weighted_last_round"] = entry["role_id"] in previous_top

    ranked = sorted(entries, key=lambda item: item.get("rolling_weight", item.get("current_weight", 0.0)), reverse=True)
    rounds_observed = int((previous or {}).get("accumulation", {}).get("rounds_observed", 0)) + 1
    return {
        "entries": ranked,
        "top_weighted": [entry["role_id"] for entry in ranked[:3]],
        "accumulation": {
            "rounds_observed": rounds_observed,
            "previous_scorecard_id": (previous or {}).get("council_scorecard_id"),
            "rolling_policy": "ema_0.35_current_0.65_previous",
        },
    }


def _role_breakdown(
    role_id: str,
    *,
    alpha_obj: Dict[str, Any],
    verdict: Dict[str, Any],
    retro: Dict[str, Any],
    capital_decision: Dict[str, Any] | None,
    guidance_summary: Dict[str, Any],
) -> Dict[str, Any]:
    target_regime = alpha_obj.get("context", {}).get("target_regime", [])
    ecology_priority = alpha_obj.get("context", {}).get("ecology_priority", "normal")
    watchpoints = retro.get("retrospective", {}).get("watchpoints", [])
    failure_surface = retro.get("retrospective", {}).get("failure_surface", [])
    learning_candidates = retro.get("learning_candidates", [])
    promoted = verdict.get("status") == "promote_to_assetization_ready"
    paper_allocated = (capital_decision or {}).get("status") == "paper_slot_allocated"
    guidance_positive = guidance_summary.get("assessment") == "positive"
    guidance_average_value = float(guidance_summary.get("average_value") or 0.0)
    guidance_rules = guidance_summary.get("gating_rules_tested", [])

    ecology_alignment = 0.45
    truth_alignment = 0.45
    falsification_value = 0.35
    capital_value = 0.35

    if ecology_priority == "high":
        ecology_alignment += 0.20
    if "harvest_active" in target_regime:
        ecology_alignment += 0.10
    if "crowded_microstructure" in target_regime:
        ecology_alignment += 0.10
    if promoted:
        truth_alignment += 0.25
    if guidance_positive:
        truth_alignment += 0.12
    if watchpoints:
        falsification_value += 0.10
    if paper_allocated:
        capital_value += 0.20

    base_weight = 1.0
    note_parts: List[str] = []

    if role_id == "retail_profiler_agent":
        ecology_alignment += 0.20
        base_weight += 0.20
        note_parts.append("central for identifying crowded prey behavior before compute is spent")
        if guidance_positive:
            base_weight += 0.08
            note_parts.append("upweighted because ecology guidance measured positively after qualification")
    elif role_id == "adversarial_simulator_agent":
        ecology_alignment += 0.22
        base_weight += 0.22
        note_parts.append("central for mapping likely harvest paths and sweep logic")
        if guidance_positive:
            base_weight += 0.10
            note_parts.append("upweighted because harvest-aware guidance survived truth evaluation")
    elif role_id == "tactical_cso_agent":
        ecology_alignment += 0.18
        truth_alignment += 0.10
        capital_value += 0.08
        base_weight += 0.24
        note_parts.append("central for translating ecology insight into survivable strategic posture")
        if guidance_positive:
            base_weight += 0.10
            note_parts.append("upweighted because tactical guidance produced measured positive contribution")
    elif role_id == "execution_engineer_agent":
        falsification_value += 0.18
        if "thin_liquidity_weekends" in failure_surface:
            base_weight += 0.12
            note_parts.append("upweighted because thin-liquidity failure surfaces remain active")
        else:
            base_weight += 0.08
            note_parts.append("important because the thesis depends on venue realism and fill survival")
        if guidance_positive and guidance_rules:
            base_weight += 0.08
            note_parts.append("upweighted because execution-sensitive guidance gates were measured, not just discussed")
    elif role_id == "statistical_prosecutor_agent":
        falsification_value += 0.22
        base_weight += 0.15
        note_parts.append("important because framing-aware stories must still survive empirical prosecution")
        if guidance_positive:
            base_weight += 0.05
            note_parts.append("upweighted because guidance survived measurement instead of remaining narrative-only")
    elif role_id == "risk_firewall_agent":
        falsification_value += 0.16
        if failure_surface:
            base_weight += 0.12
            note_parts.append("upweighted because the current alpha still carries explicit failure surfaces")
        else:
            base_weight += 0.06
            note_parts.append("important for tail-risk containment under harvest-heavy regimes")
        if guidance_positive and any("weekend" in rule or "blackout" in rule for rule in guidance_rules):
            base_weight += 0.05
            note_parts.append("upweighted because risk-oriented guidance gates showed positive contribution")
    elif role_id == "portfolio_pm_agent":
        capital_value += 0.22
        base_weight += 0.12
        note_parts.append("important because only book-relevant theses should keep budget and paper slots")
    elif role_id == "odds_trader_agent":
        ecology_alignment += 0.10
        capital_value += 0.08
        base_weight += 0.08
        note_parts.append("helpful for spotting payout deterioration when the crowd clusters in one band")
    elif role_id == "red_team_analyst_agent":
        falsification_value += 0.18
        base_weight += 0.08
        note_parts.append("helpful for identifying bait, traps, and honeypot structures")
    elif role_id == "skeptic_agent":
        falsification_value += 0.18
        base_weight += 0.10
        note_parts.append("important for blocking reactive-like theses before they consume compute")
        if guidance_positive:
            base_weight += 0.05
            note_parts.append("upweighted because reinforced skeptic constraints were validated downstream")
    elif role_id == "market_microstructure_agent":
        ecology_alignment += 0.10
        falsification_value += 0.08
        base_weight += 0.08
        note_parts.append("important because crowding and harvest zones must map to real venue behavior")
    elif role_id == "alpha_origination_agent":
        truth_alignment += 0.10
        base_weight += 0.08
        note_parts.append("important because bounded campaigns must be expressible without becoming crowd-following")
    elif role_id == "technology_evaluator_agent":
        if "technology_change" in alpha_obj.get("search_definition", {}).get("input_signal_axes", []):
            truth_alignment += 0.04
            base_weight -= 0.02
            note_parts.append("kept as a secondary contributor; technology may help search, but should not dominate ecology")
        else:
            base_weight -= 0.08
            note_parts.append("downweighted because technology novelty is not the main edge in this thesis family")
    elif role_id == "macro_regime_agent":
        ecology_alignment += 0.04
        truth_alignment += 0.02
        base_weight -= 0.02
        note_parts.append("useful as context, but not primary unless regime explains the harvest structure")
    elif role_id == "council_moderator_scribe_agent":
        base_weight += 0.03
        note_parts.append("kept slightly above neutral because bounded compression is required for honest council rounds")

    if any("crowding" in item.lower() for item in watchpoints):
        if role_id in {"retail_profiler_agent", "tactical_cso_agent", "skeptic_agent"}:
            base_weight += 0.05
            note_parts.append("still needed because crowding drift remains a live watchpoint")
    if any("post-harvest" in item.lower() for item in learning_candidates):
        if role_id in {"adversarial_simulator_agent", "tactical_cso_agent"}:
            base_weight += 0.05
            note_parts.append("supports the emerging view that post-harvest recovery is more robust than naive continuation")

    current_weight = _round3(
        base_weight
        + 0.15 * (ecology_alignment - 0.50)
        + 0.12 * (truth_alignment - 0.50)
        + 0.08 * (falsification_value - 0.35)
        + 0.05 * (capital_value - 0.35)
        + 0.05 * max(0.0, guidance_average_value - 0.50)
    )

    return {
        "role_id": role_id,
        "score_breakdown": {
            "ecology_alignment": _round3(ecology_alignment),
            "truth_alignment": _round3(truth_alignment),
            "falsification_value": _round3(falsification_value),
            "capital_relevance": _round3(capital_value),
        },
        "current_weight": current_weight,
        "notes": " ".join(note_parts),
    }


def build_council_scorecard(alpha_id: str) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    market = alpha_obj.get("context", {}).get("market", "unknown")
    thesis_id = alpha_obj.get("thesis_id")
    if not thesis_id:
        raise ValueError(f"Alpha {alpha_id} is missing thesis_id")

    verdict = load_qualification_verdict(f"qual-verdict-{alpha_id}")
    retro = load_retro_packet(f"retro-{alpha_id}")
    capital_decision = _safe_load_capital_decision(alpha_id)
    guidance_summary = verdict.get("guidance_contribution_summary", {})
    council_round = _latest_matching_council_round(alpha_id)
    thesis_portfolio = _latest_matching_thesis_portfolio(market, thesis_id)
    roles_index = _load_roles_index()
    active_roles = _load_active_council_roles()

    role_entries: List[Dict[str, Any]] = []
    for role_id in active_roles:
        role_meta = roles_index.get(role_id, {})
        role_entry = {
            "role_id": role_id,
            "title": role_meta.get("title", role_id),
            **_role_breakdown(
                role_id,
                alpha_obj=alpha_obj,
                verdict=verdict,
                retro=retro,
                capital_decision=capital_decision,
                guidance_summary=guidance_summary,
            ),
        }
        role_entries.append(role_entry)

    accumulated = _apply_accumulation(
        scorecard_id=f"council-scorecard-{alpha_id}",
        entries=role_entries,
    )
    top_roles = accumulated["top_weighted"]

    return {
        "council_scorecard_id": f"council-scorecard-{alpha_id}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "market": market,
        "alpha_id": alpha_id,
        "thesis_id": thesis_id,
        "source_council_round_id": council_round.get("council_round_id"),
        "source_thesis_portfolio_id": thesis_portfolio.get("thesis_portfolio_id"),
        "qualification_verdict_id": verdict.get("qualification_verdict_id"),
        "retro_packet_id": retro.get("retro_packet_id"),
        "truth_snapshot": {
            "verdict_status": verdict.get("status"),
            "retro_outcome_class": retro.get("outcome_class"),
            "ecology_priority": alpha_obj.get("context", {}).get("ecology_priority", "normal"),
            "capital_state": alpha_obj.get("promotion", {}).get("capital_state"),
            "guidance_contribution_summary": guidance_summary,
        },
        "roles": accumulated["entries"],
        "top_weighted_roles": top_roles,
        "accumulation": accumulated["accumulation"],
        "recommended_reweighting": {
            "increase_attention_for": top_roles,
            "keep_secondary_roles_for_context": [
                entry["role_id"]
                for entry in accumulated["entries"]
                if entry["role_id"] not in top_roles and entry["rolling_weight"] >= 1.0
            ],
            "downweight_if_future_rounds_stay_secondary": [
                entry["role_id"]
                for entry in accumulated["entries"]
                if entry["role_id"] not in top_roles and entry["rolling_weight"] < 1.0
            ],
        },
        "notes": [
            "This scorecard is bootstrap-level: it uses one realized truth loop and one retro packet, not yet multi-round tournaments.",
            "Its job is to start turning council discussion quality into role-level weighting pressure."
        ],
        "linked_rulebook_id": alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or alpha_obj.get("context", {}).get("rulebook_id"),
    }


def create_council_scorecard(alpha_id: str) -> Path:
    scorecard = build_council_scorecard(alpha_id)
    _write_scorecard_and_registry(scorecard)
    return _object_path(scorecard["council_scorecard_id"])


def load_council_scorecard(scorecard_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(scorecard_id)
    if not path.exists():
        raise FileNotFoundError(f"Council scorecard not found: {path}")
    return _read_json(path)
