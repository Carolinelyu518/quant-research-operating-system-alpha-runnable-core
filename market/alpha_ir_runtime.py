#!/usr/bin/env python3
"""Minimal Alpha IR runtime for V1."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "alpha_ir"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"

ALLOWED_SECTIONS = {
    "context",
    "search_definition",
    "constraints",
    "modeling",
    "evidence",
    "promotion",
}


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(alpha_id: str) -> Path:
    return OBJECTS_DIR / f"{alpha_id}.json"


def _registry_path(alpha_id: str) -> Path:
    return REGISTRY_DIR / f"{alpha_id}.registry.json"


def _history_path(alpha_id: str, version: int) -> Path:
    return HISTORY_DIR / f"{alpha_id}.v{version}.json"


def project_alpha_registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    search_definition = obj.get("search_definition", {})
    modeling = obj.get("modeling", {})
    promotion = obj.get("promotion", {})
    evidence = obj.get("evidence", {})
    context = obj.get("context", {})

    qualification_status = promotion.get("qualification_verdict")
    if not qualification_status and evidence.get("qualification_summary"):
        qualification_status = "present_in_evidence"

    return {
        "alpha_id": obj["alpha_id"],
        "thesis_id": obj.get("thesis_id"),
        "campaign_id": obj.get("campaign_id"),
        "version": obj.get("version", 1),
        "status": obj.get("status"),
        "market": context.get("market"),
        "market_scope": context.get("market_scope", []),
        "thesis_class": context.get("thesis_class"),
        "structural_explanation": context.get("structural_explanation"),
        "search_definition_summary": {
            "candidate_family": search_definition.get("candidate_family"),
            "label_family": search_definition.get("label_family"),
            "horizon_family": search_definition.get("horizon_family"),
        },
        "modeling_summary": {
            "model_family": modeling.get("model_family"),
            "portfolio_logic": modeling.get("portfolio_logic"),
        },
        "latest_qualification_status": qualification_status,
        "asset_state": promotion.get("asset_state"),
        "capital_state": promotion.get("capital_state"),
    }


def _write_object_and_registry(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    alpha_id = obj["alpha_id"]
    version = int(obj.get("version", 1))
    _object_path(alpha_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(alpha_id, version).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = project_alpha_registry_record(obj)
    _registry_path(alpha_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")


def create_alpha_ir(obj: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    _write_object_and_registry(obj)
    return _object_path(obj["alpha_id"])


def load_alpha_ir(alpha_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(alpha_id)
    if not path.exists():
        raise FileNotFoundError(f"Alpha IR not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def update_alpha_ir_section(alpha_id: str, section: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    if section not in ALLOWED_SECTIONS:
        raise ValueError(f"Section {section!r} is not an allowed Alpha IR runtime section")
    obj = load_alpha_ir(alpha_id)
    updated = deepcopy(obj)
    section_data = dict(updated.get(section, {}))
    section_data.update(patch)
    updated[section] = section_data
    updated["version"] = int(updated.get("version", 1)) + 1
    _write_object_and_registry(updated)
    return updated


def advance_alpha_ir_status(alpha_id: str, new_status: str) -> Dict[str, Any]:
    obj = load_alpha_ir(alpha_id)
    updated = deepcopy(obj)
    updated["status"] = new_status
    updated["version"] = int(updated.get("version", 1)) + 1
    _write_object_and_registry(updated)
    return updated
