#!/usr/bin/env python3
"""Minimal allocation runtime for V1."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

from market.alpha_ir_runtime import load_alpha_ir, update_alpha_ir_section
from market.assetization_runtime import load_alpha_asset, write_alpha_asset


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "capital_decision"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


class AllocationError(ValueError):
    """Raised when an asset is not ready for minimal allocation."""


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(decision_id: str) -> Path:
    return OBJECTS_DIR / f"{decision_id}.json"


def _registry_path(decision_id: str) -> Path:
    return REGISTRY_DIR / f"{decision_id}.registry.json"


def _history_path(decision_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{decision_id}.{safe_status}.json"


def _project_capital_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    paper_allocation = obj.get("paper_allocation", {})
    live_allocation = obj.get("live_allocation", {})
    return {
        "capital_decision_id": obj["capital_decision_id"],
        "alpha_asset_id": obj.get("alpha_asset_id"),
        "source_alpha_id": obj.get("source_alpha_id"),
        "status": obj.get("status"),
        "decision_scope": obj.get("decision_scope"),
        "paper_decision": paper_allocation.get("decision"),
        "paper_capital_fraction": paper_allocation.get("paper_capital_fraction"),
        "live_decision": live_allocation.get("decision"),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_decision_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    decision_id = obj["capital_decision_id"]
    status = obj.get("status", "draft")
    _object_path(decision_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(decision_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = _project_capital_registry_record(obj)
    _registry_path(decision_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def build_capital_decision_from_asset(asset_id: str) -> Dict[str, Any]:
    asset = load_alpha_asset(asset_id)
    if asset.get("status") != "qualified_candidate":
        raise AllocationError(f"Asset {asset_id} is not in qualified_candidate state")

    alpha_id = asset.get("source_alpha_id")
    if not alpha_id:
        raise AllocationError(f"Asset {asset_id} is missing source_alpha_id")

    alpha_obj = load_alpha_ir(alpha_id)
    promotion = alpha_obj.get("promotion", {})
    if promotion.get("asset_state") != "qualified_candidate":
        raise AllocationError(f"Alpha {alpha_id} is not in qualified_candidate asset state")

    now = datetime.now(timezone.utc).isoformat()
    return {
        "capital_decision_id": f"capital-decision-{alpha_id}",
        "created_at": now,
        "status": "paper_slot_allocated",
        "decision_scope": "paper_only",
        "alpha_asset_id": asset_id,
        "source_alpha_id": alpha_id,
        "source_thesis_id": asset.get("source_thesis_id"),
        "research_capital_action": {
            "decision": "no_change",
            "delta_compute_units": 0,
        },
        "paper_allocation": {
            "decision": "allocate_paper_slot",
            "paper_track": "shadow_paper_v1",
            "paper_capital_fraction": 0.01,
        },
        "live_allocation": {
            "decision": "no_live_capital",
            "live_capital_fraction": 0.0,
        },
        "rationale": [
            "asset passed qualification and was assetized",
            "first controlled outer-loop decision should allocate paper exposure only",
            "live capital remains gated for later approval",
        ],
        "human_approval_required": False,
        "linked_rulebook_id": alpha_obj.get("rulebook_ref", {}).get("rulebook_id"),
    }


def create_capital_decision_from_asset(asset_id: str) -> Path:
    decision_id = f"capital-decision-{asset_id.removeprefix('alpha-asset-')}"
    existing_path = _object_path(decision_id)
    if existing_path.exists():
        decision = load_capital_decision(decision_id)
    else:
        decision = build_capital_decision_from_asset(asset_id)
        _write_decision_and_registry(decision)

    asset = deepcopy(load_alpha_asset(asset_id))
    asset["allocation"] = {
        "capital_decision_id": decision["capital_decision_id"],
        "allocation_state": "paper_slot_allocated",
        "paper_track": decision["paper_allocation"]["paper_track"],
        "paper_capital_fraction": decision["paper_allocation"]["paper_capital_fraction"],
        "live_capital_fraction": decision["live_allocation"]["live_capital_fraction"],
        "last_allocation_at": decision["created_at"],
    }
    allocation_reason = (
        f"Capital decision {decision['capital_decision_id']} allocated paper slot"
    )
    state_history = []
    seen_state_reason = set()
    for entry in list(asset.get("state_history", [])):
        key = (entry.get("state"), entry.get("reason"))
        if key in seen_state_reason:
            continue
        seen_state_reason.add(key)
        state_history.append(entry)
    if not any(
        entry.get("state") == "paper_slot_allocated"
        and entry.get("reason") == allocation_reason
        for entry in state_history
    ):
        state_history.append(
            {
                "state": "paper_slot_allocated",
                "at": decision["created_at"],
                "reason": allocation_reason,
            }
        )
    asset["state_history"] = state_history
    write_alpha_asset(asset)

    alpha_obj = load_alpha_ir(decision["source_alpha_id"])
    existing_notes = list(alpha_obj.get("promotion", {}).get("promotion_notes", []))
    note = f"Capital decision {decision['capital_decision_id']} allocated paper slot for {asset_id}"
    if note not in existing_notes:
        existing_notes.append(note)
    update_alpha_ir_section(
        decision["source_alpha_id"],
        "promotion",
        {
            "capital_state": "paper_slot_allocated",
            "promotion_notes": existing_notes,
        },
    )

    return _object_path(decision["capital_decision_id"])


def load_capital_decision(decision_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(decision_id)
    if not path.exists():
        raise FileNotFoundError(f"Capital decision not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))
