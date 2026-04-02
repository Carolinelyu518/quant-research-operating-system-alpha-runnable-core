#!/usr/bin/env python3
"""Minimal qualification verdict runtime for V1."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

from market.alpha_ir_runtime import (
    advance_alpha_ir_status,
    load_alpha_ir,
    update_alpha_ir_section,
)
from market.qualification_packet_runtime import load_qualification_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "qualification_verdict"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(verdict_id: str) -> Path:
    return OBJECTS_DIR / f"{verdict_id}.json"


def _registry_path(verdict_id: str) -> Path:
    return REGISTRY_DIR / f"{verdict_id}.registry.json"


def _history_path(verdict_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{verdict_id}.{safe_status}.json"


def _project_verdict_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "qualification_verdict_id": obj["qualification_verdict_id"],
        "alpha_id": obj.get("alpha_id"),
        "qualification_packet_id": obj.get("qualification_packet_id"),
        "verdict_scope": obj.get("verdict_scope"),
        "status": obj.get("status"),
        "promotion_target": obj.get("promotion_target"),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_verdict_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    verdict_id = obj["qualification_verdict_id"]
    status = obj.get("status", "draft")
    _object_path(verdict_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(verdict_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = _project_verdict_registry_record(obj)
    _registry_path(verdict_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def _decide_status(packet: Dict[str, Any]) -> tuple[str, str]:
    falsification = packet.get("falsification_results", {})
    failed_hard_checks = falsification.get("failed_hard_checks", [])
    if failed_hard_checks:
        return "reject", "rejected"

    action = packet.get("verdict_recommendation", {}).get("action", "")
    if "promote" in action:
        return "promote_to_assetization_ready", "assetization_ready"

    return "rerun_with_constraints", "rerun_with_constraints"


def candidate_verdict_id_for_packet(packet_id: str) -> str:
    return f"qual-verdict-{packet_id}"


def canonical_verdict_id_for_alpha(alpha_id: str) -> str:
    return f"qual-verdict-{alpha_id}"


def build_verdict_from_packet(packet_id: str, verdict_scope: str = "candidate") -> Dict[str, Any]:
    packet = load_qualification_packet(packet_id)
    status, promotion_target = _decide_status(packet)
    guidance_effectiveness = packet.get("evidence_summary", {}).get("guidance_effectiveness", {})
    candidate_verdict_id = candidate_verdict_id_for_packet(packet["qualification_packet_id"])
    canonical_verdict_id = canonical_verdict_id_for_alpha(packet["alpha_id"])
    verdict_id = candidate_verdict_id if verdict_scope == "candidate" else canonical_verdict_id
    return {
        "qualification_verdict_id": verdict_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "qualification_packet_id": packet["qualification_packet_id"],
        "alpha_id": packet["alpha_id"],
        "verdict_scope": verdict_scope,
        "candidate_verdict_id": candidate_verdict_id,
        "canonical_alpha_verdict_id": canonical_verdict_id,
        "status": status,
        "falsification_summary": {
            "failed_hard_checks": packet.get("falsification_results", {}).get("failed_hard_checks", []),
            "watchpoints": packet.get("falsification_results", {}).get("remaining_watchpoints", []),
        },
        "evidence_layers": {
            "offline_research": ["offline_research"],
            "out_of_sample": ["out_of_sample"],
            "portfolio_level": ["portfolio_level"],
            "execution": ["execution"],
            "paper_live": ["paper_live"],
        },
        "promotion_target": promotion_target,
        "guidance_contribution_summary": {
            "guidance_present": guidance_effectiveness.get("guidance_present", False),
            "assessment": guidance_effectiveness.get("assessment", "not_evaluated"),
            "average_value": guidance_effectiveness.get("average_value"),
            "gating_rules_tested": guidance_effectiveness.get("gating_rules_tested", []),
        },
        "reproducibility": packet.get("reproducibility", {}),
        "linked_rulebook_id": packet.get("linked_rulebook_id"),
    }


def create_qualification_verdict_from_packet(
    packet_id: str,
    update_canonical_alpha: bool = True,
) -> Path:
    verdict = build_verdict_from_packet(packet_id, verdict_scope="candidate")
    _write_verdict_and_registry(verdict)
    if update_canonical_alpha:
        canonical_verdict = deepcopy(verdict)
        canonical_verdict["qualification_verdict_id"] = canonical_verdict["canonical_alpha_verdict_id"]
        canonical_verdict["verdict_scope"] = "canonical_alpha"
        canonical_verdict["source_candidate_verdict_id"] = verdict["qualification_verdict_id"]
        _write_verdict_and_registry(canonical_verdict)

        packet = load_qualification_packet(packet_id)
        alpha_id = packet["alpha_id"]

        update_alpha_ir_section(
            alpha_id,
            "evidence",
            {
                "qualification_summary": packet.get("evidence_summary", {}),
                "falsification_results": packet.get("falsification_results", {}),
                "guidance_contribution": verdict.get("guidance_contribution_summary", {}),
            },
        )
        update_alpha_ir_section(
            alpha_id,
            "promotion",
            {
                "qualification_verdict": canonical_verdict["status"],
                "promotion_notes": [
                    f"Candidate verdict {verdict['qualification_verdict_id']} emitted from {packet_id}",
                    f"Canonical alpha verdict {canonical_verdict['qualification_verdict_id']} refreshed from {packet_id}",
                ],
            },
        )

        if canonical_verdict["status"] == "promote_to_assetization_ready":
            advance_alpha_ir_status(alpha_id, "qualified")

    return _object_path(verdict["qualification_verdict_id"])


def load_qualification_verdict(verdict_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(verdict_id)
    if not path.exists():
        raise FileNotFoundError(f"Qualification verdict not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))
