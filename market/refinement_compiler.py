#!/usr/bin/env python3
"""Compile Alpha IR into experiment batches under the active rulebook."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from market.alpha_ir_runtime import load_alpha_ir
from market.experiment_batch_runtime import create_experiment_batch
from market.search_guidance_runtime import create_search_guidance, load_search_guidance
from market.rulebook_runtime import (
    attach_rulebook_ref,
    load_active_rulebook,
    validate_campaign_scope,
    validate_thesis_scope,
    validate_experiment_batch,
)


class RefinementCompilationError(ValueError):
    """Raised when Alpha IR cannot be compiled into an experiment batch."""


def _require_field(value: Any, field_name: str) -> None:
    if value is None:
        raise RefinementCompilationError(f"Missing required field: {field_name}")
    if isinstance(value, (list, dict, str)) and len(value) == 0:
        raise RefinementCompilationError(f"Empty required field: {field_name}")


def compile_experiment_batch_from_alpha_ir(alpha_id: str) -> Dict[str, Any]:
    rulebook = load_active_rulebook()
    alpha_obj = load_alpha_ir(alpha_id)

    validate_thesis_scope(alpha_obj, rulebook)
    validate_campaign_scope(alpha_obj, rulebook)

    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})
    modeling = alpha_obj.get("modeling", {})
    constraints = alpha_obj.get("constraints", {})

    _require_field(context.get("market"), "context.market")
    _require_field(context.get("market_scope"), "context.market_scope")
    _require_field(search_definition.get("candidate_family"), "search_definition.candidate_family")
    _require_field(search_definition.get("primitive_families"), "search_definition.primitive_families")
    _require_field(modeling.get("feature_set"), "modeling.feature_set")
    _require_field(modeling.get("label_spec"), "modeling.label_spec")
    _require_field(modeling.get("model_family"), "modeling.model_family")

    input_signal_axes = search_definition.get("input_signal_axes", [])
    primitive_families = search_definition.get("primitive_families", [])
    search_guidance_path = None
    search_guidance = None
    try:
        search_guidance_path = create_search_guidance(alpha_id)
        search_guidance = load_search_guidance(Path(search_guidance_path).stem)
    except FileNotFoundError:
        search_guidance = None
    ecology_enabled = (
        context.get("ecology_priority") == "high"
        or "market_ecology" in input_signal_axes
        or "ecology_state_features" in primitive_families
    )

    feature_search_space = list(modeling.get("feature_set", []))
    label_search_space = [modeling.get("label_spec")]
    skeptic_constraints = list(constraints.get("skeptic_constraints", []))
    gating_rules = []
    priority_hints = []
    if search_guidance:
        feature_search_space.extend(search_guidance.get("search_bias", {}).get("feature_biases", []))
        label_search_space.extend(search_guidance.get("search_bias", {}).get("label_biases", []))
        skeptic_constraints.extend(search_guidance.get("skeptic_writeback", {}).get("reinforced_constraints", []))
        gating_rules.extend(search_guidance.get("state_modeling_guidance", {}).get("gating_rules", []))
        priority_hints.extend(search_guidance.get("search_bias", {}).get("priority_changes", []))

    # Keep the search space bounded and deterministic.
    feature_search_space = list(dict.fromkeys(feature_search_space))
    label_search_space = list(dict.fromkeys(label_search_space))
    skeptic_constraints = list(dict.fromkeys(skeptic_constraints))
    gating_rules = list(dict.fromkeys(gating_rules))
    priority_hints = list(dict.fromkeys(priority_hints))

    experiment_batch = {
        "experiment_batch_id": f"exp-batch-{alpha_obj['alpha_id']}",
        "alpha_id": alpha_obj["alpha_id"],
        "thesis_id": alpha_obj.get("thesis_id"),
        "campaign_id": alpha_obj.get("campaign_id"),
        "status": "ready_for_cloud_compute",
        "runtime_profile": {
            "target_runtime": "cloud_gpu",
            "preferred_executor": "colab",
            "runtime_class": "research_inner_loop_heavy_compute",
        },
        "context": {
            "market": context.get("market"),
            "market_scope": context.get("market_scope", []),
            "target_regime": context.get("target_regime", []),
            "ecology_priority": context.get("ecology_priority", "normal"),
        },
        "search_definition": {
            "candidate_family": search_definition.get("candidate_family"),
            "primitive_families": primitive_families,
            "feature_search_space": feature_search_space,
            "label_search_space": label_search_space,
            "model_family_space": [modeling.get("model_family")],
            "portfolio_template": search_definition.get("portfolio_template") or modeling.get("portfolio_logic"),
            "priority_hints": priority_hints,
        },
        "state_modeling": {
            "enabled": ecology_enabled,
            "target_states": [
                "crowding_state",
                "harvest_state",
                "safe_execution_state",
            ] if ecology_enabled else [],
            "state_feature_families": [
                family
                for family in primitive_families
                if family in {"derivatives_structure", "venue_fragmentation", "ecology_state_features"}
            ],
            "gating_intent": (
                "avoid_joining_crowded_machine_dog_flow_and_prefer_post_harvest_or_safe_zones"
                if ecology_enabled
                else "standard_regime_gating_only"
            ),
            "gating_rules": gating_rules,
        },
        "data_window": {
            "train_start": "2024-01-01",
            "train_end": "2025-06-30",
            "validation_end": "2025-10-31",
            "test_end": "2026-02-28",
            "bar_frequency": "1h",
        },
        "constraints": {
            "turnover_expectation": constraints.get("turnover_expectation"),
            "cost_assumptions": constraints.get("cost_assumptions", {}),
            "liquidity_assumptions": constraints.get("liquidity_assumptions", {}),
            "skeptic_constraints": skeptic_constraints,
            "rejection_triggers": constraints.get("rejection_triggers", []),
        },
        "qualification_targets": {
            "required_metrics": [
                "net_information_ratio",
                "turnover",
                "max_drawdown",
                "oos_stability",
                "cost_adjusted_alpha",
            ]
            + (
                [
                    "state_gating_value",
                    "post_harvest_recovery_edge",
                    "crowding_avoidance_value",
                ]
                if ecology_enabled
                else []
            ),
            "verdict_policy": "falsification_first",
        },
    }

    experiment_batch = attach_rulebook_ref(experiment_batch, rulebook)
    experiment_batch["alpha_ref"] = {
        "alpha_id": alpha_obj["alpha_id"],
        "status": alpha_obj.get("status"),
        "version": alpha_obj.get("version"),
    }
    if search_guidance and search_guidance_path:
        experiment_batch["search_guidance_ref"] = str(search_guidance_path)

    validate_experiment_batch(experiment_batch, rulebook)
    return experiment_batch


def compile_and_store_experiment_batch(alpha_id: str) -> Path:
    batch = compile_experiment_batch_from_alpha_ir(alpha_id)
    return create_experiment_batch(batch)
