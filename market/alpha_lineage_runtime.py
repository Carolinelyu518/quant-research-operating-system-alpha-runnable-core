#!/usr/bin/env python3
"""Minimal alpha-lineage runtime for population-style search."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.selection_round_runtime import load_selection_round


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "alpha_lineage"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
SELECTION_OBJECTS_DIR = ROOT / "market" / "runtime" / "selection_round" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(lineage_id: str) -> Path:
    return OBJECTS_DIR / f"{lineage_id}.json"


def _history_path(lineage_id: str, generation: int) -> Path:
    return HISTORY_DIR / f"{lineage_id}.g{generation}.json"


def _registry_path(lineage_id: str) -> Path:
    return REGISTRY_DIR / f"{lineage_id}.registry.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _latest_selection_round_id(alpha_id: str) -> str:
    if not SELECTION_OBJECTS_DIR.exists():
        raise FileNotFoundError("No selection_round runtime objects found")
    rounds: List[Dict[str, Any]] = []
    for path in SELECTION_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            rounds.append(payload)
    if not rounds:
        raise FileNotFoundError(f"No selection rounds found for alpha_id {alpha_id}")
    rounds.sort(key=lambda item: int(item.get("generation", 0)), reverse=True)
    return rounds[0]["selection_round_id"]


def _root_seed_node(alpha_obj: Dict[str, Any]) -> Dict[str, Any]:
    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})
    target_regime = context.get("target_regime", [])
    if isinstance(target_regime, dict):
        ecology_assumptions = [key for key, value in target_regime.items() if value]
    elif isinstance(target_regime, list):
        ecology_assumptions = list(target_regime)
    else:
        ecology_assumptions = []
    return {
        "candidate_id": f"seed-{alpha_obj['alpha_id']}",
        "generation": 0,
        "parent_candidate_id": None,
        "creation_operator": "thesis_seed",
        "mutation_summary": "seeded from council-shaped thesis and canonical alpha object",
        "ecology_assumptions": ecology_assumptions,
        "candidate_family": search_definition.get("candidate_family"),
        "status": "ancestor",
        "refs": {
            "alpha_id": alpha_obj["alpha_id"],
        },
    }


def _infer_creation_operator(candidate: Dict[str, Any]) -> str:
    if candidate.get("search_guidance_id"):
        return "council_guidance_mutator"
    target_states = candidate.get("selection_signature", {}).get("target_states", [])
    if target_states:
        return "ecology_state_filter_mutator"
    return "baseline_compiler"


def _mutation_summary(candidate: Dict[str, Any]) -> str:
    signature = candidate.get("selection_signature", {})
    gates = signature.get("guidance_gating_rules", [])
    target_states = signature.get("target_states", [])
    if gates:
        return f"added guidance-backed gating: {', '.join(gates)}"
    if target_states:
        return f"activated ecology targets: {', '.join(target_states)}"
    return "baseline descendant compiled without guidance writeback"


def _candidate_status(candidate_id: str, selection_round: Dict[str, Any]) -> str:
    if candidate_id in selection_round.get("elite_survivors", []):
        return "elite_survivor"
    if candidate_id in selection_round.get("diversity_survivors", []):
        return "diversity_survivor"
    return "rejected"


def _candidate_node(candidate: Dict[str, Any], selection_round: Dict[str, Any], parent_candidate_id: str) -> Dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "generation": int(selection_round.get("generation", 1)),
        "parent_candidate_id": parent_candidate_id,
        "creation_operator": _infer_creation_operator(candidate),
        "mutation_summary": _mutation_summary(candidate),
        "ecology_assumptions": candidate.get("selection_signature", {}).get("target_states", []),
        "candidate_family": candidate.get("selection_signature", {}).get("candidate_family"),
        "status": _candidate_status(candidate["candidate_id"], selection_round),
        "refs": {
            "experiment_batch_id": candidate.get("experiment_batch_id"),
            "qualification_packet_id": candidate.get("qualification_packet_id"),
            "qualification_verdict_id": candidate.get("qualification_verdict_id"),
            "search_guidance_id": candidate.get("search_guidance_id"),
        },
        "score_vector": candidate.get("score_vector", {}),
    }


def _registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    candidate_nodes = obj.get("candidate_nodes", [])
    return {
        "alpha_lineage_id": obj["alpha_lineage_id"],
        "root_alpha_id": obj.get("root_alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "campaign_id": obj.get("campaign_id"),
        "source_selection_round_id": obj.get("source_selection_round_id"),
        "source_population_id": obj.get("source_population_id"),
        "current_generation": obj.get("current_generation"),
        "candidate_node_count": len(candidate_nodes),
        "elite_survivor_count": sum(1 for node in candidate_nodes if node.get("status") == "elite_survivor"),
        "diversity_survivor_count": sum(1 for node in candidate_nodes if node.get("status") == "diversity_survivor"),
        "rejected_count": sum(1 for node in candidate_nodes if node.get("status") == "rejected"),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_lineage(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    lineage_id = obj["alpha_lineage_id"]
    generation = int(obj.get("current_generation", 0))
    _object_path(lineage_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(lineage_id, generation).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _registry_path(lineage_id).write_text(json.dumps(_registry_record(obj), indent=2), encoding="utf-8")


def build_alpha_lineage(*, alpha_id: str, selection_round_id: str | None = None) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    selection_round = load_selection_round(selection_round_id or _latest_selection_round_id(alpha_id))
    root_node = _root_seed_node(alpha_obj)
    candidate_nodes = [root_node]
    for candidate in selection_round.get("evaluated_candidates", []):
        candidate_nodes.append(_candidate_node(candidate, selection_round, root_node["candidate_id"]))

    return {
        "alpha_lineage_id": f"lineage-{alpha_id}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "root_alpha_id": alpha_id,
        "market": alpha_obj.get("context", {}).get("market"),
        "thesis_id": alpha_obj.get("thesis_id"),
        "campaign_id": alpha_obj.get("campaign_id"),
        "source_selection_round_id": selection_round["selection_round_id"],
        "source_population_id": selection_round.get("source_population_id"),
        "current_generation": int(selection_round.get("generation", 0)),
        "candidate_nodes": candidate_nodes,
        "lineage_notes": [
            "This first lineage object preserves ancestry for same-alpha descendants.",
            "Current parent assignment is shallow: all current descendants branch from the thesis seed.",
            "Later versions can extend to deeper multi-generation mutation trees and crossover edges.",
        ],
        "linked_rulebook_id": alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or alpha_obj.get("context", {}).get("rulebook_id"),
    }


def create_alpha_lineage(*, alpha_id: str, selection_round_id: str | None = None) -> Path:
    obj = build_alpha_lineage(alpha_id=alpha_id, selection_round_id=selection_round_id)
    _write_lineage(obj)
    return _object_path(obj["alpha_lineage_id"])


def load_alpha_lineage(lineage_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(lineage_id)
    if not path.exists():
        raise FileNotFoundError(f"Alpha lineage not found: {path}")
    return _read_json(path)
