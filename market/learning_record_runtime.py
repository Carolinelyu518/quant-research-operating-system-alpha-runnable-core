#!/usr/bin/env python3
"""Bootstrap learning record runtime for accepted patch proposals."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict

from market.patch_proposal_runtime import load_patch_proposal
from market.retro_packet_runtime import load_retro_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "learning_record"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(record_id: str) -> Path:
    return OBJECTS_DIR / f"{record_id}.json"


def _registry_path(record_id: str) -> Path:
    return REGISTRY_DIR / f"{record_id}.registry.json"


def _history_path(record_id: str, adoption_state: str) -> Path:
    safe_state = adoption_state.replace("/", "_")
    return HISTORY_DIR / f"{record_id}.{safe_state}.json"


def _write_record(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    record_id = obj["learning_record_id"]
    adoption_state = obj.get("adoption_state", "candidate")
    _object_path(record_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(record_id, adoption_state).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "learning_record_id": record_id,
        "alpha_id": obj.get("alpha_id"),
        "learning_type": obj.get("learning_type"),
        "adoption_state": obj.get("adoption_state"),
        "confidence": obj.get("confidence"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }
    _registry_path(record_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def load_learning_record(record_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(record_id)
    if not path.exists():
        raise FileNotFoundError(f"Learning record not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def build_learning_record_from_patch(patch_id: str) -> Dict[str, Any]:
    patch = load_patch_proposal(patch_id)
    if patch.get("status") not in {"accepted_for_trial", "accepted_for_shared_memory"}:
        raise ValueError(f"Patch {patch_id} is not accepted and cannot become a learning record")

    retro = load_retro_packet(patch["source_retro_packet_id"])
    adoption_state = (
        "candidate_for_shared_memory"
        if patch.get("status") == "accepted_for_shared_memory"
        else "trial_patch_adopted"
    )

    return {
        "learning_record_id": f"learning-{patch['alpha_id']}-{patch_id.split('-')[-1]}",
        "source_retro_packet_id": patch["source_retro_packet_id"],
        "source_patch_proposal_id": patch_id,
        "alpha_id": patch["alpha_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "learning_type": patch.get("learning_type"),
        "learning_summary": patch.get("learning_summary"),
        "reusable_rule": patch.get("reusable_rule"),
        "applicable_markets": [load_retro_packet(patch["source_retro_packet_id"]).get("alpha_id").split("-")[1]] if "-" in patch["alpha_id"] else [],
        "applicable_thesis_classes": [retro.get("thesis_id")],
        "evidence_refs": [
            retro.get("qualification_packet_id"),
            retro.get("qualification_verdict_id"),
            patch_id,
        ],
        "confidence": patch.get("confidence"),
        "adoption_state": adoption_state,
        "truth_status": patch.get("truth_status"),
        "linked_rulebook_id": patch.get("linked_rulebook_id"),
    }


def create_learning_record_from_patch(patch_id: str) -> Path:
    obj = build_learning_record_from_patch(patch_id)
    _write_record(obj)
    return _object_path(obj["learning_record_id"])
