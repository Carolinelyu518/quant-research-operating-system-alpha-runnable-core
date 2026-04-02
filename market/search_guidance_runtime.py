#!/usr/bin/env python3
"""Council-to-search writeback runtime."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.openai_responses_runtime import latest_council_reasoning_response_for_alpha


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "search_guidance"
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


def _object_path(guidance_id: str) -> Path:
    return OBJECTS_DIR / f"{guidance_id}.json"


def _history_path(guidance_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{guidance_id}.{status.replace('/', '_')}.json"


def _registry_path(guidance_id: str) -> Path:
    return REGISTRY_DIR / f"{guidance_id}.registry.json"


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _derive_search_guidance(alpha_id: str) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    response = latest_council_reasoning_response_for_alpha(alpha_id)
    if not response:
        raise FileNotFoundError(f"No council reasoning response found for {alpha_id}")

    structured = response.get("structured_output", {})
    refinement_notes = structured.get("thesis_refinement_notes", [])
    skeptic_reinforcements = structured.get("skeptic_reinforcements", [])
    research_priority_adjustments = structured.get("research_priority_adjustments", [])
    ecology_links = structured.get("new_ecology_links", [])

    feature_biases: List[str] = []
    label_biases: List[str] = []
    gating_rules: List[str] = []

    for note in refinement_notes:
        summary = note.get("summary", "").lower()
        if "post-harvest" in summary or "aftermath" in summary:
            feature_biases.append("after_harvest_window_detector")
            gating_rules.append("post_harvest_aftermath_only")
        if "multi-venue" in summary or "cross-venue" in summary:
            feature_biases.append("cross_venue_exhaustion_confirmation")
            gating_rules.append("require_cross_venue_consensus")
        if "weekend" in summary:
            gating_rules.append("weekend_suppression_or_threshold_raise")
        if "event-aware" in summary or "macro" in summary:
            gating_rules.append("scheduled_event_blackout_then_aftermath_reentry")
        if "label discipline" in summary:
            label_biases.append("short_horizon_reversal_after_impact_only")
        if "exhaustion confirmation" in summary:
            feature_biases.append("oi_funding_basis_normalization")

    for item in ecology_links:
        link = item.get("link", "")
        if "safe_execution_zone" in link:
            feature_biases.append("safe_execution_zone_router")
        if "fragmented_but_active" in link or "venue_fragmentation" in link:
            feature_biases.append("venue_fragmentation_cost_features")
        if "crowding_zone" in link:
            feature_biases.append("crowding_to_forced_flow_transition")

    skeptic_rules = [entry.get("constraint") for entry in skeptic_reinforcements if entry.get("constraint")]
    priority_changes = [entry.get("change") for entry in research_priority_adjustments if entry.get("change")]

    return {
        "search_guidance_id": f"search-guidance-{alpha_id}",
        "created_at": _now_iso(),
        "status": "active",
        "alpha_id": alpha_id,
        "thesis_id": alpha_obj.get("thesis_id"),
        "source_reasoning_response_id": response.get("council_reasoning_response_id"),
        "search_bias": {
            "feature_biases": _dedupe(feature_biases),
            "label_biases": _dedupe(label_biases),
            "priority_changes": _dedupe(priority_changes),
        },
        "state_modeling_guidance": {
            "gating_rules": _dedupe(gating_rules),
            "ecology_links": [item.get("link") for item in ecology_links if item.get("link")],
            "headline": response.get("council_reasoning_digest", {}).get("headline"),
        },
        "skeptic_writeback": {
            "reinforced_constraints": _dedupe(skeptic_rules),
        },
    }


def create_search_guidance(alpha_id: str) -> Path:
    ensure_runtime_layout()
    obj = _derive_search_guidance(alpha_id)
    guidance_id = obj["search_guidance_id"]
    _object_path(guidance_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(guidance_id, obj["status"]).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "search_guidance_id": guidance_id,
        "alpha_id": obj.get("alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "source_reasoning_response_id": obj.get("source_reasoning_response_id"),
        "feature_bias_count": len(obj.get("search_bias", {}).get("feature_biases", [])),
        "gating_rule_count": len(obj.get("state_modeling_guidance", {}).get("gating_rules", [])),
        "created_at": obj.get("created_at"),
    }
    _registry_path(guidance_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return _object_path(guidance_id)


def load_search_guidance(guidance_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(guidance_id)
    if not path.exists():
        raise FileNotFoundError(f"Search guidance not found: {path}")
    return _read_json(path)
