#!/usr/bin/env python3
"""Minimal retro packet runtime for the research learning loop."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.qualification_packet_runtime import load_qualification_packet
from market.qualification_verdict_runtime import load_qualification_verdict


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "retro_packet"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(retro_id: str) -> Path:
    return OBJECTS_DIR / f"{retro_id}.json"


def _registry_path(retro_id: str) -> Path:
    return REGISTRY_DIR / f"{retro_id}.registry.json"


def _history_path(retro_id: str, outcome_class: str) -> Path:
    safe = outcome_class.replace("/", "_")
    return HISTORY_DIR / f"{retro_id}.{safe}.json"


def _project_retro_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "retro_packet_id": obj["retro_packet_id"],
        "alpha_id": obj.get("alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "qualification_packet_id": obj.get("qualification_packet_id"),
        "qualification_verdict_id": obj.get("qualification_verdict_id"),
        "outcome_class": obj.get("outcome_class"),
        "repair_targets": obj.get("repair_targets", []),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_retro_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    retro_id = obj["retro_packet_id"]
    outcome_class = obj.get("outcome_class", "unknown")
    _object_path(retro_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(retro_id, outcome_class).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _registry_path(retro_id).write_text(
        json.dumps(_project_retro_registry_record(obj), indent=2),
        encoding="utf-8",
    )


def _derive_outcome_class(verdict_status: str, packet: Dict[str, Any]) -> str:
    watchpoints = packet.get("falsification_results", {}).get("remaining_watchpoints", [])
    if verdict_status == "promote_to_assetization_ready":
        return "promoted_with_watchpoints" if watchpoints else "promoted_clean"
    if verdict_status == "reject":
        return "rejected"
    return "rerun_with_constraints"


def _derive_failure_surface(packet: Dict[str, Any], alpha_obj: Dict[str, Any]) -> List[str]:
    surfaces: List[str] = []
    soft_failures = packet.get("falsification_results", {}).get("soft_failures", [])
    watchpoints = packet.get("falsification_results", {}).get("remaining_watchpoints", [])
    if any("weekend" in item.lower() for item in soft_failures):
        surfaces.append("thin_liquidity_weekends")
    if any("crowding" in item.lower() or "harvest" in item.lower() for item in watchpoints):
        surfaces.append("ecology_drift_risk")
    if alpha_obj.get("context", {}).get("ecology_priority") == "high" and "ecology_drift_risk" not in surfaces:
        surfaces.append("ecology_priority_present")
    return surfaces


def _derive_repair_targets(alpha_obj: Dict[str, Any], packet: Dict[str, Any]) -> List[str]:
    targets = ["search_space_patch", "skeptic_rule_patch"]
    if alpha_obj.get("context", {}).get("ecology_priority") == "high":
        targets.append("feature_family_patch")
    if packet.get("falsification_results", {}).get("failed_hard_checks"):
        targets.append("role_prompt_patch")
    return targets


def _derive_learning_candidates(alpha_obj: Dict[str, Any], packet: Dict[str, Any]) -> List[str]:
    candidates = []
    if alpha_obj.get("context", {}).get("ecology_priority") == "high":
        candidates.append(
            "crowding-aware gating should remain active even after qualification because ecology drift remains a live risk"
        )
    for note in packet.get("falsification_results", {}).get("remaining_watchpoints", []):
        if "crowding" in note.lower():
            candidates.append(
                "post-harvest recovery setups may be more robust than naive continuation in crowded zones"
            )
            break
    return candidates


def build_retro_packet_from_verdict(verdict_id: str) -> Dict[str, Any]:
    verdict = load_qualification_verdict(verdict_id)
    packet = load_qualification_packet(verdict["qualification_packet_id"])
    alpha_obj = load_alpha_ir(verdict["alpha_id"])
    context = alpha_obj.get("context", {})
    soft_failures = packet.get("falsification_results", {}).get("soft_failures", [])
    watchpoints = packet.get("falsification_results", {}).get("remaining_watchpoints", [])

    return {
        "retro_packet_id": f"retro-{verdict['alpha_id']}",
        "alpha_id": verdict["alpha_id"],
        "thesis_id": alpha_obj.get("thesis_id"),
        "qualification_packet_id": packet["qualification_packet_id"],
        "qualification_verdict_id": verdict["qualification_verdict_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "outcome_class": _derive_outcome_class(verdict["status"], packet),
        "ecology_context": {
            "ecology_priority": context.get("ecology_priority", "normal"),
            "target_regime": context.get("target_regime", []),
        },
        "retrospective": {
            "what_worked": [
                "thesis reached qualification gate with bounded search space",
            ]
            + (
                ["qualification survived falsification-first checks"]
                if verdict["status"] == "promote_to_assetization_ready"
                else []
            ),
            "what_failed": soft_failures,
            "watchpoints": watchpoints,
            "failure_surface": _derive_failure_surface(packet, alpha_obj),
        },
        "repair_targets": _derive_repair_targets(alpha_obj, packet),
        "learning_candidates": _derive_learning_candidates(alpha_obj, packet),
        "linked_rulebook_id": verdict.get("linked_rulebook_id"),
    }


def create_retro_packet_from_verdict(verdict_id: str) -> Path:
    retro = build_retro_packet_from_verdict(verdict_id)
    _write_retro_and_registry(retro)
    return _object_path(retro["retro_packet_id"])


def load_retro_packet(retro_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(retro_id)
    if not path.exists():
        raise FileNotFoundError(f"Retro packet not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))
