#!/usr/bin/env python3
"""Normalize a cloud result payload into a qualification packet."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict

from market.experiment_batch_runtime import load_experiment_batch
from market.qualification_packet_runtime import create_qualification_packet
from market.search_guidance_runtime import load_search_guidance


def _load_search_guidance_from_batch(batch: Dict[str, Any]) -> Dict[str, Any] | None:
    guidance_ref = batch.get("search_guidance_ref")
    if not guidance_ref:
        return None
    guidance_id = Path(guidance_ref).stem
    try:
        return load_search_guidance(guidance_id)
    except FileNotFoundError:
        return None


def _build_guidance_evaluation(
    batch: Dict[str, Any],
    cloud_result: Dict[str, Any],
) -> Dict[str, Any]:
    search_guidance = _load_search_guidance_from_batch(batch)
    guidance_effect = cloud_result.get("guidance_effect", {})
    measured = {
        "after_harvest_window_value": guidance_effect.get("after_harvest_window_value"),
        "cross_venue_confirmation_value": guidance_effect.get("cross_venue_confirmation_value"),
        "event_blackout_value": guidance_effect.get("event_blackout_value"),
        "weekend_guardrail_value": guidance_effect.get("weekend_guardrail_value"),
    }
    populated = [value for value in measured.values() if isinstance(value, (int, float))]
    average_value = sum(populated) / len(populated) if populated else None
    assessment = "not_evaluated"
    if average_value is not None:
        if average_value >= 0.55:
            assessment = "positive"
        elif average_value >= 0.35:
            assessment = "mixed"
        else:
            assessment = "weak"

    return {
        "guidance_present": bool(search_guidance),
        "source_search_guidance_id": search_guidance.get("search_guidance_id") if search_guidance else None,
        "feature_biases_tested": search_guidance.get("search_bias", {}).get("feature_biases", []) if search_guidance else [],
        "gating_rules_tested": search_guidance.get("state_modeling_guidance", {}).get("gating_rules", []) if search_guidance else [],
        "measured_contribution": measured,
        "average_value": average_value,
        "assessment": assessment,
    }


def _default_packet_id(batch: Dict[str, Any]) -> str:
    canonical_batch_id = f"exp-batch-{batch['alpha_id']}"
    if batch.get("experiment_batch_id") == canonical_batch_id:
        return f"qual-packet-{batch['alpha_id']}"
    return f"qual-packet-{batch['experiment_batch_id']}"


def build_qualification_packet_from_cloud_result(
    experiment_batch_id: str,
    cloud_result: Dict[str, Any],
) -> Dict[str, Any]:
    batch = load_experiment_batch(experiment_batch_id)
    metrics = cloud_result.get("metrics", {})
    guidance_evaluation = _build_guidance_evaluation(batch, cloud_result)

    packet = {
        "qualification_packet_id": _default_packet_id(batch),
        "alpha_id": batch["alpha_id"],
        "experiment_batch_id": batch["experiment_batch_id"],
        "status": "ready_for_verdict",
        "evidence_summary": {
            "offline_research": {
                "net_information_ratio": metrics.get("net_information_ratio"),
                "turnover": metrics.get("turnover"),
                "max_drawdown": metrics.get("max_drawdown"),
            },
            "out_of_sample": {
                "oos_information_ratio": metrics.get("oos_information_ratio"),
                "sign_consistency": metrics.get("sign_consistency"),
            },
            "portfolio_level": {
                "book_overlap_estimate": metrics.get("book_overlap_estimate"),
                "marginal_diversification_score": metrics.get("marginal_diversification_score"),
            },
            "execution": {
                "cost_adjusted_alpha": metrics.get("cost_adjusted_alpha"),
                "slippage_stress_survives": metrics.get("slippage_stress_survives"),
            },
            "guidance_effectiveness": guidance_evaluation,
            "paper_live": {
                "available": False,
                "notes": [],
            },
        },
        "falsification_results": cloud_result.get("falsification", {}),
        "verdict_recommendation": {
            "action": "promote_to_qualification_verdict",
            "reason": "Cloud result has been normalized into a gate-ready packet.",
            "next_action": "emit qualification_verdict under qualification logic",
        },
        "reproducibility": cloud_result.get("reproducibility", {}),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "linked_rulebook_id": batch.get("rulebook_ref", {}).get("rulebook_id"),
        "alpha_ref": batch.get("alpha_ref", {}),
    }
    return packet


def import_cloud_result_to_qualification_packet(
    experiment_batch_id: str,
    cloud_result_path: Path,
) -> Path:
    cloud_result = json.loads(cloud_result_path.read_text(encoding="utf-8"))
    packet = build_qualification_packet_from_cloud_result(experiment_batch_id, cloud_result)
    return create_qualification_packet(packet)
