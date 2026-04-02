#!/usr/bin/env python3
"""Minimal qualification packet runtime for V1."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "qualification_packet"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(packet_id: str) -> Path:
    return OBJECTS_DIR / f"{packet_id}.json"


def _registry_path(packet_id: str) -> Path:
    return REGISTRY_DIR / f"{packet_id}.registry.json"


def _history_path(packet_id: str, status: str) -> Path:
    safe_status = status.replace("/", "_")
    return HISTORY_DIR / f"{packet_id}.{safe_status}.json"


def project_evidence_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "qualification_packet_id": obj["qualification_packet_id"],
        "alpha_id": obj.get("alpha_id"),
        "experiment_batch_id": obj.get("experiment_batch_id"),
        "status": obj.get("status"),
        "evidence_summary": obj.get("evidence_summary", {}),
        "falsification_results": obj.get("falsification_results", {}),
        "reproducibility": obj.get("reproducibility", {}),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_packet_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    packet_id = obj["qualification_packet_id"]
    status = obj.get("status", "draft")
    _object_path(packet_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(packet_id, status).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = project_evidence_registry_record(obj)
    _registry_path(packet_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def create_qualification_packet(obj: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    _write_packet_and_registry(obj)
    return _object_path(obj["qualification_packet_id"])


def load_qualification_packet(packet_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(packet_id)
    if not path.exists():
        raise FileNotFoundError(f"Qualification packet not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def update_qualification_packet_status(
    packet_id: str,
    new_status: str,
    metadata: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    obj = load_qualification_packet(packet_id)
    updated = deepcopy(obj)
    updated["status"] = new_status
    if metadata:
        updated.update(metadata)
    _write_packet_and_registry(updated)
    return updated
