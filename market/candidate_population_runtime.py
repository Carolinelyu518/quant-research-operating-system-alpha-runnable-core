#!/usr/bin/env python3
"""Minimal candidate population runtime for population-style search."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.experiment_batch_runtime import load_experiment_batch
from market.qualification_packet_runtime import load_qualification_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "candidate_population"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
QUAL_PACKET_OBJECTS_DIR = ROOT / "market" / "runtime" / "qualification_packet" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(population_id: str) -> Path:
    return OBJECTS_DIR / f"{population_id}.json"


def _history_path(population_id: str, version: int) -> Path:
    return HISTORY_DIR / f"{population_id}.v{version}.json"


def _registry_path(population_id: str) -> Path:
    return REGISTRY_DIR / f"{population_id}.registry.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _next_population_version(alpha_id: str) -> int:
    ensure_runtime_layout()
    versions: List[int] = []
    for path in OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            versions.append(int(payload.get("version", 0)))
    return (max(versions) + 1) if versions else 1


def _latest_packet_ids_for_alpha(alpha_id: str) -> List[str]:
    if not QUAL_PACKET_OBJECTS_DIR.exists():
        raise FileNotFoundError("No qualification_packet runtime objects found")
    packets: List[Dict[str, Any]] = []
    for path in QUAL_PACKET_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            packets.append(payload)
    if not packets:
        raise FileNotFoundError(f"No qualification packets found for alpha_id {alpha_id}")
    packets = sorted(packets, key=lambda item: item.get("created_at", ""), reverse=True)
    return [payload["qualification_packet_id"] for payload in packets]


def _member_entry(packet_id: str) -> Dict[str, Any]:
    packet = load_qualification_packet(packet_id)
    batch = load_experiment_batch(packet["experiment_batch_id"])
    guidance = packet.get("evidence_summary", {}).get("guidance_effectiveness", {})
    variant_type = "guidance_aware" if guidance.get("guidance_present") else "baseline"
    return {
        "candidate_id": f"cand-{packet['experiment_batch_id']}",
        "qualification_packet_id": packet["qualification_packet_id"],
        "experiment_batch_id": packet["experiment_batch_id"],
        "variant_type": variant_type,
        "search_guidance_ref": batch.get("search_guidance_ref"),
        "candidate_family": batch.get("search_definition", {}).get("candidate_family"),
        "feature_search_space_size": len(batch.get("search_definition", {}).get("feature_search_space", [])),
        "label_search_space_size": len(batch.get("search_definition", {}).get("label_search_space", [])),
        "gating_rules": batch.get("state_modeling", {}).get("gating_rules", []),
        "guidance_average_value": guidance.get("average_value"),
        "guidance_assessment": guidance.get("assessment"),
        "oos_information_ratio": packet.get("evidence_summary", {}).get("out_of_sample", {}).get("oos_information_ratio"),
        "created_at": packet.get("created_at"),
    }


def _registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "candidate_population_id": obj["candidate_population_id"],
        "alpha_id": obj.get("alpha_id"),
        "thesis_id": obj.get("thesis_id"),
        "campaign_id": obj.get("campaign_id"),
        "version": obj.get("version"),
        "member_count": len(obj.get("members", [])),
        "variant_types": sorted({member.get("variant_type") for member in obj.get("members", []) if member.get("variant_type")}),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_population(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    population_id = obj["candidate_population_id"]
    version = int(obj.get("version", 1))
    _object_path(population_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(population_id, version).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _registry_path(population_id).write_text(json.dumps(_registry_record(obj), indent=2), encoding="utf-8")


def build_candidate_population(
    *,
    alpha_id: str,
    qualification_packet_ids: List[str] | None = None,
) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    packet_ids = qualification_packet_ids or _latest_packet_ids_for_alpha(alpha_id)
    members = [_member_entry(packet_id) for packet_id in packet_ids]
    version = _next_population_version(alpha_id)
    return {
        "candidate_population_id": f"candidate-population-{alpha_id}-v{version}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "version": version,
        "alpha_id": alpha_id,
        "thesis_id": alpha_obj.get("thesis_id"),
        "campaign_id": alpha_obj.get("campaign_id"),
        "market": alpha_obj.get("context", {}).get("market"),
        "population_mode": "same_alpha_descendants",
        "member_qualification_packet_ids": packet_ids,
        "members": members,
        "population_notes": [
            "This is the first bounded population object: it groups multiple descendants under one alpha path.",
            "Current scope is same-alpha descendants only; later versions can expand to multi-alpha thesis populations.",
        ],
        "linked_rulebook_id": alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or alpha_obj.get("context", {}).get("rulebook_id"),
    }


def create_candidate_population(
    *,
    alpha_id: str,
    qualification_packet_ids: List[str] | None = None,
) -> Path:
    obj = build_candidate_population(alpha_id=alpha_id, qualification_packet_ids=qualification_packet_ids)
    _write_population(obj)
    return _object_path(obj["candidate_population_id"])


def load_candidate_population(population_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(population_id)
    if not path.exists():
        raise FileNotFoundError(f"Candidate population not found: {path}")
    return _read_json(path)
