#!/usr/bin/env python3
"""Minimal assetization runtime for V1."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

from market.alpha_ir_runtime import advance_alpha_ir_status, load_alpha_ir, update_alpha_ir_section


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "alpha_asset"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


class AssetizationError(ValueError):
    """Raised when an alpha object is not ready for assetization."""


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(asset_id: str) -> Path:
    return OBJECTS_DIR / f"{asset_id}.json"


def _registry_path(asset_id: str) -> Path:
    return REGISTRY_DIR / f"{asset_id}.registry.json"


def _history_path(asset_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{asset_id}.{safe_status}.json"


def _project_asset_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    qualification_reference = obj.get("qualification_reference", {})
    deployment_shape = obj.get("deployment_shape", {})
    health = obj.get("health", {})
    return {
        "alpha_asset_id": obj["alpha_asset_id"],
        "status": obj.get("status"),
        "source_alpha_id": obj.get("source_alpha_id"),
        "source_thesis_id": obj.get("source_thesis_id"),
        "qualification_reference": qualification_reference,
        "deployment_shape": deployment_shape,
        "health_state": health.get("health_state"),
        "last_health_review_at": health.get("last_health_review_at"),
    }


def _write_asset_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    asset_id = obj["alpha_asset_id"]
    status = obj.get("status", "qualified_candidate")
    _object_path(asset_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(asset_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = _project_asset_registry_record(obj)
    _registry_path(asset_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def write_alpha_asset(obj: Dict[str, Any]) -> Path:
    _write_asset_and_registry(obj)
    return _object_path(obj["alpha_asset_id"])


def build_alpha_asset_from_alpha_ir(alpha_id: str) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    if alpha_obj.get("status") != "qualified":
        raise AssetizationError(f"Alpha {alpha_id} is not qualified")

    promotion = alpha_obj.get("promotion", {})
    if promotion.get("qualification_verdict") != "promote_to_assetization_ready":
        raise AssetizationError(
            f"Alpha {alpha_id} does not have an assetization-ready qualification verdict"
        )

    now = datetime.now(timezone.utc).isoformat()
    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})

    return {
        "alpha_asset_id": f"alpha-asset-{alpha_id}",
        "created_at": now,
        "status": "qualified_candidate",
        "source_alpha_id": alpha_obj["alpha_id"],
        "source_thesis_id": alpha_obj.get("thesis_id"),
        "qualification_reference": {
            "qualification_verdict": promotion.get("qualification_verdict"),
            "evidence_score": None,
        },
        "deployment_shape": {
            "market": context.get("market"),
            "execution_mode": search_definition.get("portfolio_template"),
            "rebalance_frequency": search_definition.get("horizon_family"),
            "capacity_band": "unknown_yet",
        },
        "state_history": [
            {
                "state": "qualified_candidate",
                "at": now,
                "reason": "promoted from qualified alpha object",
            }
        ],
        "health": {
            "health_state": "unreviewed",
            "drift_flags": [],
            "last_health_review_at": now,
        },
    }


def create_alpha_asset_from_alpha_ir(alpha_id: str) -> Path:
    asset = build_alpha_asset_from_alpha_ir(alpha_id)
    _write_asset_and_registry(asset)

    update_alpha_ir_section(
        alpha_id,
        "promotion",
        {
            "asset_state": "qualified_candidate",
            "promotion_notes": [
                f"Asset {asset['alpha_asset_id']} created from {alpha_id}"
            ],
        },
    )
    advance_alpha_ir_status(alpha_id, "assetized")
    return _object_path(asset["alpha_asset_id"])


def load_alpha_asset(asset_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(asset_id)
    if not path.exists():
        raise FileNotFoundError(f"Alpha asset not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))
