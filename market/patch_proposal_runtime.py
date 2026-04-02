#!/usr/bin/env python3
"""Bootstrap patch proposal runtime for the learning loop."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.allocation_runtime import load_capital_decision
from market.alpha_ir_runtime import load_alpha_ir
from market.council_scorecard_runtime import load_council_scorecard
from market.operator_scorecard_runtime import load_operator_scorecard
from market.qualification_verdict_runtime import load_qualification_verdict
from market.retro_packet_runtime import load_retro_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "patch_proposal"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(patch_id: str) -> Path:
    return OBJECTS_DIR / f"{patch_id}.json"


def _registry_path(patch_id: str) -> Path:
    return REGISTRY_DIR / f"{patch_id}.registry.json"


def _history_path(patch_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{patch_id}.{safe_status}.json"


def _write_patch(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    patch_id = obj["patch_proposal_id"]
    status = obj.get("status", "proposed")
    _object_path(patch_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(patch_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "patch_proposal_id": patch_id,
        "alpha_id": obj.get("alpha_id"),
        "patch_type": obj.get("patch_type"),
        "target_component": obj.get("target_component"),
        "status": obj.get("status"),
        "confidence": obj.get("confidence"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }
    _registry_path(patch_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def _safe_load_capital_decision(alpha_id: str) -> Dict[str, Any] | None:
    decision_id = f"capital-decision-{alpha_id}"
    try:
        return load_capital_decision(decision_id)
    except FileNotFoundError:
        return None


def _safe_load_council_scorecard(alpha_id: str) -> Dict[str, Any] | None:
    try:
        return load_council_scorecard(f"council-scorecard-{alpha_id}")
    except FileNotFoundError:
        return None


def _safe_load_operator_scorecard(alpha_id: str) -> Dict[str, Any] | None:
    try:
        return load_operator_scorecard(f"operator-scorecard-{alpha_id}")
    except FileNotFoundError:
        return None


def _relevant_role_ids(patch_type: str) -> List[str]:
    if patch_type in {"skeptic_rule_patch", "role_prompt_patch"}:
        return [
            "skeptic_agent",
            "statistical_prosecutor_agent",
            "risk_firewall_agent",
            "tactical_cso_agent",
        ]
    return []


def _relevant_operator_prefixes(patch_type: str) -> List[str]:
    if patch_type == "feature_family_patch":
        return [
            "guidance_feature::",
            "state_feature_family::",
            "mutation_operator::post_harvest_recovery_mutator",
        ]
    if patch_type == "search_space_patch":
        return [
            "guidance_gate::",
            "mutation_operator::ecology_state_filter_mutator",
        ]
    return []


def _mean(values: List[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _scorecard_support_snapshot(patch_type: str, alpha_id: str) -> Dict[str, Any]:
    council = _safe_load_council_scorecard(alpha_id)
    operator = _safe_load_operator_scorecard(alpha_id)
    relevant_roles = _relevant_role_ids(patch_type)
    relevant_prefixes = _relevant_operator_prefixes(patch_type)

    council_entries = []
    if council and relevant_roles:
        council_entries = [
            entry for entry in council.get("roles", [])
            if entry.get("role_id") in relevant_roles
        ]

    operator_entries = []
    if operator and relevant_prefixes:
        for entry in operator.get("operators", []):
            operator_id = entry.get("operator_id", "")
            if any(
                operator_id == prefix or operator_id.startswith(prefix)
                for prefix in relevant_prefixes
            ):
                operator_entries.append(entry)

    council_support = _mean([
        float(entry.get("rolling_weight", entry.get("current_weight", 0.0)))
        for entry in council_entries
    ])
    operator_support = _mean([
        float(entry.get("rolling_weight", entry.get("current_weight", 0.0)))
        for entry in operator_entries
    ])

    support_strength = _mean([
        value for value in [council_support, operator_support] if value is not None
    ])

    if support_strength is None:
        support_assessment = "no_scorecard_signal"
    elif support_strength >= 1.25:
        support_assessment = "strong_positive"
    elif support_strength >= 1.05:
        support_assessment = "positive"
    elif support_strength >= 0.90:
        support_assessment = "neutral"
    else:
        support_assessment = "negative"

    return {
        "council_scorecard_id": council.get("council_scorecard_id") if council else None,
        "operator_scorecard_id": operator.get("operator_scorecard_id") if operator else None,
        "council_support": round(council_support, 3) if council_support is not None else None,
        "operator_support": round(operator_support, 3) if operator_support is not None else None,
        "support_strength": round(support_strength, 3) if support_strength is not None else None,
        "support_assessment": support_assessment,
        "relevant_roles": [entry.get("role_id") for entry in council_entries],
        "relevant_operators": [entry.get("operator_id") for entry in operator_entries[:12]],
    }


def _patch_specs_from_retro(retro: Dict[str, Any], alpha_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    learning_candidates = retro.get("learning_candidates", [])
    watchpoints = retro.get("retrospective", {}).get("watchpoints", [])
    failed = retro.get("retrospective", {}).get("what_failed", [])
    patch_specs: List[Dict[str, Any]] = []

    for patch_type in retro.get("repair_targets", []):
        if patch_type == "skeptic_rule_patch":
            patch_specs.append(
                {
                    "patch_type": patch_type,
                    "target_component": "thesis_formation_council",
                    "proposal_summary": "Strengthen default skepticism against crowd-following entries inside active harvest zones.",
                    "proposed_change": {
                        "add_constraint": "reject breakout-chasing entries when crowding and harvest signals co-occur unless post-harvest recovery thesis is explicit",
                        "reason": learning_candidates[0] if learning_candidates else "current edge survives by avoiding prey behavior rather than joining it",
                    },
                    "confidence": 0.78 if watchpoints else 0.66,
                    "requires_human_review": False,
                    "learning_type": "ecology_guardrail",
                    "learning_summary": "Crowding-aware skeptic rules should remain active after qualification because ecology drift remains a live risk.",
                    "reusable_rule": "Do not let naive continuation inside harvest-active crowded zones pass as a primary thesis.",
                }
            )
        elif patch_type == "feature_family_patch":
            patch_specs.append(
                {
                    "patch_type": patch_type,
                    "target_component": "refinement_compiler",
                    "proposal_summary": "Increase budget for ecology-state feature families around post-harvest recovery and crowding drift.",
                    "proposed_change": {
                        "upweight_feature_family": "ecology_state_features",
                        "keep_feature_family": ["derivatives_structure", "venue_fragmentation"],
                        "reason": next(
                            (item for item in learning_candidates if "post-harvest" in item.lower()),
                            "ecology-aware state features are part of the survivor path",
                        ),
                    },
                    "confidence": 0.74,
                    "requires_human_review": False,
                    "learning_type": "feature_family_preference",
                    "learning_summary": "Post-harvest recovery and crowding-aware gating deserve more search weight than naive continuation-style variants.",
                    "reusable_rule": "Prefer ecology-state features when harvest-active and crowded-microstructure regimes co-occur.",
                }
            )
        elif patch_type == "search_space_patch":
            patch_specs.append(
                {
                    "patch_type": patch_type,
                    "target_component": "refinement_compiler",
                    "proposal_summary": "Tighten search space around thin-liquidity weekends and active harvest zones.",
                    "proposed_change": {
                        "tighten_holding_windows": ["30m", "2h"],
                        "exclude_contexts": ["thin_liquidity_weekends"],
                        "add_no_trade_zone": "obvious harvest zone unless thesis explicitly targets aftermath recovery",
                        "reason": failed[0] if failed else "selection should penalize contexts where ecology drift makes the edge fragile",
                    },
                    "confidence": 0.71,
                    "requires_human_review": False,
                    "learning_type": "search_space_guardrail",
                    "learning_summary": "Search space should be tighter in thin-liquidity and harvest-active contexts.",
                    "reusable_rule": "Shrink search space before compute when weekend liquidity is thin or harvest structure is too obvious.",
                }
            )
        elif patch_type == "role_prompt_patch":
            patch_specs.append(
                {
                    "patch_type": patch_type,
                    "target_component": "agent_role_charters",
                    "proposal_summary": "Strengthen ecology-specific language in role prompts where failure motifs keep recurring.",
                    "proposed_change": {
                        "role_prompt_adjustment": "increase emphasis on crowding drift and thin-liquidity failure surfaces",
                        "reason": "role prompts should over-index less on generic alpha language and more on ecology failure surfaces",
                    },
                    "confidence": 0.58,
                    "requires_human_review": True,
                    "learning_type": "role_prompt_adjustment",
                    "learning_summary": "Role prompts may need more explicit ecology-failure emphasis.",
                    "reusable_rule": "Only widen role prompts if repeated truth loops show consistent blind spots.",
                }
            )

    return patch_specs


def build_patch_proposals_from_retro(retro_id: str) -> List[Dict[str, Any]]:
    retro = load_retro_packet(retro_id)
    alpha_id = retro["alpha_id"]
    alpha_obj = load_alpha_ir(alpha_id)
    patch_specs = _patch_specs_from_retro(retro, alpha_obj)

    proposals: List[Dict[str, Any]] = []
    for index, spec in enumerate(patch_specs, start=1):
        proposals.append(
            {
                "patch_proposal_id": f"patch-{alpha_id}-{index:03d}",
                "source_retro_packet_id": retro_id,
                "alpha_id": alpha_id,
                "patch_type": spec["patch_type"],
                "target_component": spec["target_component"],
                "proposal_summary": spec["proposal_summary"],
                "proposed_change": spec["proposed_change"],
                "confidence": spec["confidence"],
                "requires_human_review": spec["requires_human_review"],
                "status": "proposed",
                "learning_type": spec["learning_type"],
                "learning_summary": spec["learning_summary"],
                "reusable_rule": spec["reusable_rule"],
                "truth_status": None,
                "truth_basis": {
                    "retro_outcome_class": retro.get("outcome_class"),
                    "failure_surface": retro.get("retrospective", {}).get("failure_surface", []),
                    "watchpoints": retro.get("retrospective", {}).get("watchpoints", []),
                },
                "linked_rulebook_id": retro.get("linked_rulebook_id"),
            }
        )
    return proposals


def create_patch_proposals_from_retro(retro_id: str) -> List[Path]:
    proposals = build_patch_proposals_from_retro(retro_id)
    paths: List[Path] = []
    for proposal in proposals:
        _write_patch(proposal)
        paths.append(_object_path(proposal["patch_proposal_id"]))
    return paths


def load_patch_proposal(patch_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(patch_id)
    if not path.exists():
        raise FileNotFoundError(f"Patch proposal not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def review_patch_proposal(patch_id: str) -> Dict[str, Any]:
    proposal = load_patch_proposal(patch_id)
    alpha_id = proposal["alpha_id"]
    verdict = load_qualification_verdict(f"qual-verdict-{alpha_id}")
    capital_decision = _safe_load_capital_decision(alpha_id)
    support_snapshot = _scorecard_support_snapshot(proposal.get("patch_type", ""), alpha_id)

    updated = dict(proposal)
    updated["reviewed_at"] = datetime.now(timezone.utc).isoformat()
    updated["truth_basis"]["qualification_verdict_status"] = verdict["status"]
    updated["truth_basis"]["capital_state"] = (capital_decision or {}).get("status")
    updated["truth_basis"]["scorecard_support"] = support_snapshot

    if proposal.get("requires_human_review"):
        updated["status"] = "pending_human_review"
        updated["truth_status"] = "needs_human_judgement"
        updated["acceptance_reason"] = "patch type changes role behavior directly and should not auto-adopt"
    elif verdict["status"] == "promote_to_assetization_ready":
        support_strength = support_snapshot.get("support_strength")
        strong_support = support_strength is not None and support_strength >= 1.05
        if (capital_decision or {}).get("status") == "paper_slot_allocated" and strong_support:
            updated["status"] = "accepted_for_shared_memory"
            updated["truth_status"] = "accepted_with_accumulated_scorecard_support"
            updated["acceptance_reason"] = "patch aligns with a promoted alpha, paper allocation, and positive accumulated scorecard support"
        elif (capital_decision or {}).get("status") == "paper_slot_allocated":
            updated["status"] = "accepted_for_trial"
            updated["truth_status"] = "accepted_under_live_guardrails"
            updated["acceptance_reason"] = "surviving alpha reached paper allocation, but accumulated scorecard support is not yet strong enough for shared memory"
        else:
            updated["status"] = "accepted_for_trial"
            updated["truth_status"] = "accepted_under_qualification_truth"
            updated["acceptance_reason"] = "patch aligns with a promoted verdict, but still lacks outer-loop confirmation"
    elif verdict["status"] == "rerun_with_constraints":
        if support_snapshot.get("support_assessment") == "negative":
            updated["status"] = "rejected"
            updated["truth_status"] = "rejected_by_truth"
            updated["acceptance_reason"] = "rerun-path patch also lacks scorecard support and should not be adopted yet"
        else:
            updated["status"] = "accepted_for_trial"
            updated["truth_status"] = "accepted_for_rerun_path"
            updated["acceptance_reason"] = "patch directly addresses rerun constraints and remains plausible under current scorecard support"
    else:
        updated["status"] = "rejected"
        updated["truth_status"] = "rejected_by_truth"
        updated["acceptance_reason"] = "downstream truth did not produce enough support to adopt this patch"

    _write_patch(updated)
    return updated


def rollback_patch_proposal(patch_id: str, reason: str) -> Dict[str, Any]:
    proposal = load_patch_proposal(patch_id)
    support_snapshot = _scorecard_support_snapshot(proposal.get("patch_type", ""), proposal["alpha_id"])
    updated = dict(proposal)
    updated["status"] = "rolled_back"
    updated["rollback_reason"] = reason
    updated["rolled_back_at"] = datetime.now(timezone.utc).isoformat()
    updated["truth_status"] = "rolled_back_after_degradation"
    updated.setdefault("truth_basis", {})
    updated["truth_basis"]["rollback_support_snapshot"] = support_snapshot
    _write_patch(updated)
    return updated


def _rollback_decision_for_proposal(proposal: Dict[str, Any]) -> Dict[str, Any]:
    alpha_id = proposal["alpha_id"]
    verdict = load_qualification_verdict(f"qual-verdict-{alpha_id}")
    support_snapshot = _scorecard_support_snapshot(proposal.get("patch_type", ""), alpha_id)

    should_rollback = False
    reasons: List[str] = []
    current_status = proposal.get("status")
    support_assessment = support_snapshot.get("support_assessment")
    support_strength = support_snapshot.get("support_strength")

    if current_status not in {"accepted_for_shared_memory", "accepted_for_trial"}:
        return {
            "patch_proposal_id": proposal["patch_proposal_id"],
            "status": current_status,
            "should_rollback": False,
            "reason": "patch not in an adopted state",
            "support_snapshot": support_snapshot,
            "qualification_verdict_status": verdict.get("status"),
        }

    if verdict.get("status") != "promote_to_assetization_ready":
        should_rollback = True
        reasons.append(f"qualification verdict degraded to {verdict.get('status')}")

    if current_status == "accepted_for_shared_memory":
        if support_assessment in {"negative", "no_scorecard_signal"}:
            should_rollback = True
            reasons.append(f"scorecard support degraded to {support_assessment}")
        elif support_strength is not None and float(support_strength) < 1.0:
            should_rollback = True
            reasons.append(f"scorecard support dropped below shared-memory floor ({support_strength})")
    elif current_status == "accepted_for_trial":
        if support_assessment == "negative":
            should_rollback = True
            reasons.append("trial patch lost scorecard support")

    if not reasons:
        reasons.append("support remains above rollback threshold")

    return {
        "patch_proposal_id": proposal["patch_proposal_id"],
        "status": current_status,
        "should_rollback": should_rollback,
        "reason": "; ".join(reasons),
        "support_snapshot": support_snapshot,
        "qualification_verdict_status": verdict.get("status"),
    }


def autonomous_patch_guard(alpha_id: str | None = None) -> List[Dict[str, Any]]:
    ensure_runtime_layout()
    proposals: List[Dict[str, Any]] = []
    for path in sorted(OBJECTS_DIR.glob("*.json")):
        proposal = load_patch_proposal(path.stem)
        if alpha_id and proposal.get("alpha_id") != alpha_id:
            continue
        proposals.append(proposal)

    results: List[Dict[str, Any]] = []
    for proposal in proposals:
        decision = _rollback_decision_for_proposal(proposal)
        if decision["should_rollback"]:
            updated = rollback_patch_proposal(
                proposal["patch_proposal_id"],
                f"autonomous rollback: {decision['reason']}",
            )
            updated.setdefault("autonomous_guard", {})
            updated["autonomous_guard"]["decision"] = decision
            _write_patch(updated)
            results.append(
                {
                    "patch_proposal_id": proposal["patch_proposal_id"],
                    "action": "rolled_back",
                    "reason": decision["reason"],
                    "support_snapshot": decision["support_snapshot"],
                    "qualification_verdict_status": decision["qualification_verdict_status"],
                }
            )
        else:
            results.append(
                {
                    "patch_proposal_id": proposal["patch_proposal_id"],
                    "action": "kept",
                    "reason": decision["reason"],
                    "support_snapshot": decision["support_snapshot"],
                    "qualification_verdict_status": decision["qualification_verdict_status"],
                }
            )
    return results
