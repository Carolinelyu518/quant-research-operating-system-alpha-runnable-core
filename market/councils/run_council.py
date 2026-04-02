#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from market.alpha_ir_runtime import load_alpha_ir, update_alpha_ir_section
from market.context_digest_runtime import write_context_digest
from market.council_memory_runtime import create_council_memory_packet
from market.openai_responses_runtime import create_council_reasoning_request, latest_council_reasoning_response_for_alpha
from market.rulebook_runtime import load_active_rulebook, validate_thesis_scope


def read_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def classify_input_packet(payload: Dict[str, Any]) -> str:
    if "council_memory_packet_id" in payload:
        return "council_memory_packet"
    if "market_ecology_packet_id" in payload:
        return "market_ecology_packet"
    if "market_structure_packet_id" in payload:
        return "market_structure_packet"
    if "macro_event_packet_id" in payload:
        return "macro_event_packet"
    if "technology_review_packet_id" in payload:
        return "technology_review_packet"
    if "internal_failure_packet_id" in payload:
        return "internal_failure_packet"
    return "unknown"


def load_council_inputs(paths: List[str]) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    packets: Dict[str, Dict[str, Any]] = {}
    resolved_paths: List[str] = []
    for raw in paths:
        path = Path(raw).resolve()
        payload = read_json(path)
        packets[classify_input_packet(payload)] = payload
        resolved_paths.append(str(path))
    return packets, resolved_paths


def _unique(items: List[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def _public_council_style() -> str:
    return os.getenv("COUNCIL_STYLE", "pluggable_public_release")


def _dominant_triangle(style: str) -> List[str]:
    if style == "public_generalist":
        return [
            "retail_profiler_agent",
            "adversarial_simulator_agent",
            "tactical_cso_agent",
        ]
    return [
        "alpha_origination_agent",
        "portfolio_pm_agent",
        "skeptic_agent",
    ]


def _portfolio_theme(style: str) -> str:
    if style in {"pluggable_public_release", "public_generalist"}:
        return "pluggable thesis portfolio shaped by the active council framing and current truth pressure"
    return "pluggable thesis portfolio shaped by the active council framing and current truth pressure"


def _budget_reason(style: str) -> str:
    if style in {"pluggable_public_release", "public_generalist"}:
        return "thesis survived current council framing and earned bounded research budget under truth-aware review"
    return "thesis survived current council framing and earned bounded research budget under truth-aware review"


def _summary_note(style: str) -> str:
    if style in {"pluggable_public_release", "public_generalist"}:
        return (
            "This council run consumed structured state, market, macro, technology, "
            "and failure packets, then wrote framing-aware thesis-facing enrichments "
            "back into the canonical alpha object."
        )
    return (
        "This council run consumed structured input packets and wrote framing-aware "
        "thesis enrichments back into the canonical alpha object without forcing one "
        "public discussion style."
    )


def derive_council_enrichment(
    alpha_obj: Dict[str, Any],
    rulebook: Dict[str, Any],
    packets: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})
    constraints = alpha_obj.get("constraints", {})

    market_packet = packets.get("market_structure_packet", {})
    ecology_packet = packets.get("market_ecology_packet", {})
    macro_packet = packets.get("macro_event_packet", {})
    tech_packet = packets.get("technology_review_packet", {})
    failure_packet = packets.get("internal_failure_packet", {})
    council_memory_packet = packets.get("council_memory_packet", {})

    target_regime = list(context.get("target_regime", []))
    if macro_packet.get("macro_regime"):
        target_regime.append(macro_packet["macro_regime"])
    if market_packet.get("liquidation_pressure_state"):
        pressure = str(market_packet["liquidation_pressure_state"])
        if "squeeze" in pressure or "liquidation" in pressure:
            target_regime.append("liquidation_rich")
    if ecology_packet.get("harvest_zones"):
        target_regime.append("harvest_active")
    if ecology_packet.get("crowding_zones"):
        target_regime.append("crowded_microstructure")
    target_regime = _unique(target_regime)

    primitive_families = list(search_definition.get("primitive_families", []))
    if market_packet.get("funding_state") or market_packet.get("basis_state") or market_packet.get("open_interest_state"):
        primitive_families.append("derivatives_structure")
    if market_packet.get("fragmentation_notes"):
        primitive_families.append("venue_fragmentation")
    if ecology_packet:
        primitive_families.append("ecology_state_features")
    primitive_families = _unique(primitive_families)

    skeptic_constraints = list(constraints.get("skeptic_constraints", []))
    for motif in failure_packet.get("qualification_rejection_motifs", []):
        skeptic_constraints.append(f"watch historical rejection motif: {motif}")
    for pattern in failure_packet.get("repeated_overfit_patterns", []):
        skeptic_constraints.append(f"avoid repeated overfit pattern: {pattern}")
    for zone in ecology_packet.get("harvest_zones", []):
        skeptic_constraints.append(
            f"avoid obvious harvest zone unless thesis explicitly targets post-harvest aftermath: {zone.get('pattern')}"
        )
    for zone in ecology_packet.get("crowding_zones", []):
        skeptic_constraints.append(
            f"avoid joining crowded execution zone without edge over clustered reactive behavior: {zone.get('pattern')}"
        )
    for issue in council_memory_packet.get("active_unresolved_questions", []):
        skeptic_constraints.append(f"respect unresolved council issue before widening scope: {issue.get('question')}")
    skeptic_constraints = _unique(skeptic_constraints)

    foundational_why_now = context.get("foundational_why_now")
    if not foundational_why_now:
        foundational_why_now = str(context.get("why_now", "")).split(" | ")[0]

    why_now_parts = [foundational_why_now]
    if market_packet.get("liquidity_state"):
        why_now_parts.append(f"market structure: {market_packet['liquidity_state']}")
    if market_packet.get("liquidation_pressure_state"):
        why_now_parts.append(f"liquidation context: {market_packet['liquidation_pressure_state']}")
    if ecology_packet.get("crowding_zones"):
        why_now_parts.append(
            f"ecology: crowding visible in {len(ecology_packet['crowding_zones'])} zones"
        )
    if ecology_packet.get("harvest_zones"):
        why_now_parts.append(
            f"ecology: harvest behavior visible in {len(ecology_packet['harvest_zones'])} zones"
        )
    if macro_packet.get("macro_regime"):
        why_now_parts.append(f"macro regime: {macro_packet['macro_regime']}")
    if tech_packet.get("title") and tech_packet.get("recommended_action"):
        why_now_parts.append(
            f"technology signal: {tech_packet['title']} ({tech_packet['recommended_action']})"
        )
    why_now = " | ".join([part for part in why_now_parts if part])

    context_patch = {
        "foundational_why_now": foundational_why_now,
        "why_now": why_now,
        "target_regime": target_regime,
        "input_packet_refs": {name: packet.get(f"{name}_id", packet.get("technology_review_packet_id"))
                              for name, packet in packets.items()
                              if name != "unknown"},
        "ecology_priority": "high" if ecology_packet else "normal",
        "council_memory_ref": council_memory_packet.get("council_memory_packet_id"),
    }

    search_patch = {
        "primitive_families": primitive_families,
        "input_signal_axes": _unique(
            [
                "market_ecology" if ecology_packet else "",
                "market_microstructure" if market_packet else "",
                "macro_regime" if macro_packet else "",
                "technology_change" if tech_packet else "",
                "failure_memory" if failure_packet else "",
            ]
        ),
    }

    constraint_patch = {
        "skeptic_constraints": skeptic_constraints,
    }

    council_view = {
        "market_ecology_digest": {
            "crowding_zone_count": len(ecology_packet.get("crowding_zones", [])),
            "harvest_zone_count": len(ecology_packet.get("harvest_zones", [])),
            "liquidation_cluster_count": len(ecology_packet.get("liquidation_risk_clusters", [])),
            "safe_execution_zone_count": len(ecology_packet.get("safe_execution_zones", [])),
            "ecology_shift_notes": ecology_packet.get("ecology_shift_notes", []),
        } if ecology_packet else {},
        "market_structure_digest": {
            "liquidity_state": market_packet.get("liquidity_state"),
            "basis_state": market_packet.get("basis_state"),
            "open_interest_state": market_packet.get("open_interest_state"),
            "liquidation_pressure_state": market_packet.get("liquidation_pressure_state"),
        } if market_packet else {},
        "macro_digest": {
            "macro_regime": macro_packet.get("macro_regime"),
            "risk_context": macro_packet.get("risk_context"),
            "scheduled_events": macro_packet.get("scheduled_events", []),
        } if macro_packet else {},
        "technology_digest": {
            "title": tech_packet.get("title"),
            "classified_targets": tech_packet.get("classified_targets", []),
            "recommended_action": tech_packet.get("recommended_action"),
        } if tech_packet else {},
        "failure_digest": {
            "failed_thesis_ids": failure_packet.get("failed_thesis_ids", []),
            "qualification_rejection_motifs": failure_packet.get("qualification_rejection_motifs", []),
            "repeated_overfit_patterns": failure_packet.get("repeated_overfit_patterns", []),
        } if failure_packet else {},
        "council_memory_digest": {
            "episode_count": len(council_memory_packet.get("relevant_episodes", [])),
            "lesson_count": len(council_memory_packet.get("durable_lessons", [])),
            "open_issue_count": len(council_memory_packet.get("active_unresolved_questions", [])),
            "mask_out": council_memory_packet.get("mask_out", []),
        } if council_memory_packet else {},
        "external_reasoning_digest": {},
    }

    external_reasoning = latest_council_reasoning_response_for_alpha(alpha_obj.get("alpha_id"))
    if external_reasoning:
        council_view["external_reasoning_digest"] = {
            "response_id": external_reasoning.get("response_id"),
            "headline": external_reasoning.get("council_reasoning_digest", {}).get("headline"),
            "thesis_refinement_note_count": external_reasoning.get("council_reasoning_digest", {}).get("thesis_refinement_note_count"),
            "skeptic_reinforcement_count": external_reasoning.get("council_reasoning_digest", {}).get("skeptic_reinforcement_count"),
            "research_priority_adjustment_count": external_reasoning.get("council_reasoning_digest", {}).get("research_priority_adjustment_count"),
        }

    return {
        "context_patch": context_patch,
        "search_patch": search_patch,
        "constraint_patch": constraint_patch,
        "council_view": council_view,
        "packet_types_seen": sorted([name for name in packets.keys() if name != "unknown"]),
        "rulebook_guardrails": {
            "active_markets": rulebook.get("active_markets", []),
            "allowed_thesis_classes": rulebook.get("allowed_thesis_classes", []),
            "allowed_primitive_families": rulebook.get("allowed_primitive_families", []),
        },
    }


def build_thesis_council_summary(
    alpha_obj: Dict[str, Any],
    task_definition: Dict[str, Any],
    phase_prompts: Dict[str, Any],
    rulebook: Dict[str, Any],
    inputs_received: list[str],
    council_enrichment: Dict[str, Any],
) -> Dict[str, Any]:
    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})
    constraints = alpha_obj.get("constraints", {})
    council_style = _public_council_style()

    return {
        "council": "thesis_formation_council",
        "council_mode": council_style,
        "dominant_triangle": _dominant_triangle(council_style),
        "runtime_status": "object_chain_ready",
        "alpha_ref": {
            "alpha_id": alpha_obj.get("alpha_id"),
            "status": alpha_obj.get("status"),
            "version": alpha_obj.get("version"),
        },
        "rulebook_ref": alpha_obj.get("rulebook_ref", {}),
        "inputs_received": inputs_received,
        "packet_types_seen": council_enrichment.get("packet_types_seen", []),
        "task_definition": task_definition,
        "phases": phase_prompts,
        "council_view": council_enrichment.get("council_view", {}),
        "generated_packets": {
            "alpha_thesis": {
                "thesis_id": alpha_obj.get("thesis_id"),
                "market": context.get("market"),
                "thesis_class": context.get("thesis_class"),
                "structural_explanation": context.get("structural_explanation"),
                "why_now": context.get("why_now"),
                "target_regime": context.get("target_regime", []),
            },
            "origination_campaign": {
                "campaign_id": alpha_obj.get("campaign_id"),
                "candidate_family": search_definition.get("candidate_family"),
                "primitive_families": search_definition.get("primitive_families", []),
                "label_family": search_definition.get("label_family"),
                "horizon_family": search_definition.get("horizon_family"),
            },
            "candidate_model_hypothesis": {
                "model_family": alpha_obj.get("modeling", {}).get("model_family"),
                "portfolio_logic": alpha_obj.get("modeling", {}).get("portfolio_logic"),
            },
            "skeptic_constraint_packet": {
                "skeptic_constraints": constraints.get("skeptic_constraints", []),
                "rejection_triggers": constraints.get("rejection_triggers", []),
            },
            "thesis_portfolio": {
                "portfolio_theme": _portfolio_theme(council_style),
                "primary_alpha_id": alpha_obj.get("alpha_id"),
                "ecology_priority": context.get("ecology_priority", "normal"),
            },
            "research_priority_packet": {
                "priority_class": "high" if context.get("ecology_priority") == "high" else "normal",
                "budget_reason": _budget_reason(council_style),
                "campaign_id": alpha_obj.get("campaign_id"),
            },
            "council_memory_packet": {
                "memory_ref": context.get("council_memory_ref"),
                "open_issue_count": council_enrichment.get("council_view", {}).get("council_memory_digest", {}).get("open_issue_count", 0),
            },
        },
        "quality_notes": council_enrichment.get("rulebook_guardrails", {}),
        "note": _summary_note(council_style),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Scaffolded runner for crewAI-style councils")
    parser.add_argument("--council", required=True, choices=["thesis_formation_council", "technology_evaluator", "weekly_agent_council"])
    parser.add_argument("--input", action="append", default=[], help="input json paths")
    parser.add_argument("--alpha-id", help="Existing alpha_id in the alpha_ir runtime")
    parser.add_argument("--update-alpha", action="store_true", help="Refresh alpha_ir sections from council-derived packet views")
    parser.add_argument("--reasoning-backend", choices=["local", "openai_responses"], default="local")
    parser.add_argument("--responses-model", default="gpt-5")
    parser.add_argument("--previous-response-id")
    parser.add_argument("--responses-conversation")
    args = parser.parse_args()

    roles = read_json(ROOT / "roles.json")
    tasks = read_json(ROOT / "tasks.json")
    phase_prompts = read_json(ROOT / "phase_prompts.json")
    council_packets, inputs_received = load_council_inputs(args.input)

    if args.council == "thesis_formation_council" and args.alpha_id:
        rulebook = load_active_rulebook()
        alpha_obj = load_alpha_ir(args.alpha_id)
        validate_thesis_scope(alpha_obj, rulebook)
        if "council_memory_packet" not in council_packets:
            memory_path = create_council_memory_packet(args.alpha_id)
            council_packets["council_memory_packet"] = read_json(memory_path)
            inputs_received.append(str(memory_path))
        council_enrichment = derive_council_enrichment(alpha_obj, rulebook, council_packets)

        if args.update_alpha:
            update_alpha_ir_section(
                args.alpha_id,
                "context",
                {
                    "council_last_run": "thesis_formation_council",
                    "rulebook_id": rulebook["rulebook_id"],
                    **council_enrichment["context_patch"],
                },
            )
            update_alpha_ir_section(
                args.alpha_id,
                "search_definition",
                {
                    "council_phase_stack": tasks["thesis_formation_council"]["phases"],
                    **council_enrichment["search_patch"],
                },
            )
            update_alpha_ir_section(
                args.alpha_id,
                "constraints",
                {
                    "council_review_status": "reviewed_under_active_rulebook",
                    **council_enrichment["constraint_patch"],
                },
            )
            alpha_obj = load_alpha_ir(args.alpha_id)

        payload = build_thesis_council_summary(
            alpha_obj=alpha_obj,
            task_definition=tasks.get(args.council, {}),
            phase_prompts=phase_prompts.get(args.council, {}),
            rulebook=rulebook,
            inputs_received=inputs_received,
            council_enrichment=council_enrichment,
        )
        if args.reasoning_backend == "openai_responses":
            context_digest_path = write_context_digest(args.alpha_id)
            context_digest = read_json(context_digest_path)
            reasoning_request_path = create_council_reasoning_request(
                alpha_obj=alpha_obj,
                council_summary=payload,
                context_digest=context_digest,
                council_memory_packet=council_packets["council_memory_packet"],
                model=args.responses_model,
                previous_response_id=args.previous_response_id,
                conversation=args.responses_conversation,
            )
            payload["external_reasoning_layer"] = {
                "backend": "openai_responses",
                "mode": "prepared_not_invoked",
                "request_ref": str(reasoning_request_path),
                "context_digest_ref": str(context_digest_path),
                "model": args.responses_model,
                "boundary": "reasoning_only_memory_backbone_remains_local",
            }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    payload = {
      "council": args.council,
      "roles": roles.get(args.council, []),
      "task_definition": tasks.get(args.council, {}),
      "phase_prompts": phase_prompts.get(args.council, {}),
      "inputs_received": inputs_received,
      "runtime_status": "scaffold_only",
      "note": "This runner defines the council contract and role surface. It is ready to be wired to crewAI once dependencies are installed."
    }

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
