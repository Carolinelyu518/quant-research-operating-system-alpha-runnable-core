#!/usr/bin/env python3
"""Minimal experiment batch runtime for V1."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "experiment_batch"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(batch_id: str) -> Path:
    return OBJECTS_DIR / f"{batch_id}.json"


def _registry_path(batch_id: str) -> Path:
    return REGISTRY_DIR / f"{batch_id}.registry.json"


def _history_path(batch_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{batch_id}.{safe_status}.json"


def project_batch_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    runtime_profile = obj.get("runtime_profile", {})
    return {
        "experiment_batch_id": obj["experiment_batch_id"],
        "alpha_id": obj.get("alpha_id"),
        "campaign_id": obj.get("campaign_id"),
        "runtime_target": runtime_profile.get("target_runtime"),
        "runtime_profile": runtime_profile,
        "status": obj.get("status"),
        "submitted_at": obj.get("submitted_at"),
        "completed_at": obj.get("completed_at"),
        "retry_count": obj.get("retry_count", 0),
        "artifacts_location": obj.get("artifacts_location"),
        "replay_metadata": obj.get("replay_metadata", {}),
    }


def _write_batch_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    batch_id = obj["experiment_batch_id"]
    status = obj.get("status", "draft")
    _object_path(batch_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(batch_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = project_batch_registry_record(obj)
    _registry_path(batch_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def create_experiment_batch(obj: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    _write_batch_and_registry(obj)
    return _object_path(obj["experiment_batch_id"])


def load_experiment_batch(batch_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(batch_id)
    if not path.exists():
        raise FileNotFoundError(f"Experiment batch not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def update_experiment_batch_status(
    batch_id: str,
    new_status: str,
    runtime_metadata: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    obj = load_experiment_batch(batch_id)
    updated = deepcopy(obj)
    updated["status"] = new_status
    if runtime_metadata:
        updated.update(runtime_metadata)
    _write_batch_and_registry(updated)
    return updated
