#!/usr/bin/env python3
"""Minimal Rulebook runtime for V1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "rulebook"
ACTIVE_RULEBOOK_PATH = RUNTIME_DIR / "active_rulebook.json"


class RulebookValidationError(ValueError):
    """Raised when an object violates the active rulebook."""


def ensure_runtime_layout() -> None:
    (RUNTIME_DIR / "history").mkdir(parents=True, exist_ok=True)


def load_active_rulebook() -> Dict[str, Any]:
    ensure_runtime_layout()
    if not ACTIVE_RULEBOOK_PATH.exists():
        raise FileNotFoundError(f"Active rulebook not found: {ACTIVE_RULEBOOK_PATH}")
    return json.loads(ACTIVE_RULEBOOK_PATH.read_text(encoding="utf-8"))


def _require_allowed(value: str, allowed: Iterable[str], field_name: str) -> None:
    allowed_set = set(allowed)
    if value not in allowed_set:
      raise RulebookValidationError(
          f"{field_name}={value!r} is not allowed by the active rulebook"
      )


def _require_all_allowed(values: Iterable[str], allowed: Iterable[str], field_name: str) -> None:
    allowed_set = set(allowed)
    for value in values:
        if value not in allowed_set:
            raise RulebookValidationError(
                f"{field_name} contains disallowed value {value!r}"
            )


def validate_thesis_scope(obj: Dict[str, Any], rulebook: Dict[str, Any] | None = None) -> None:
    rulebook = rulebook or load_active_rulebook()
    market = (
        obj.get("context", {}).get("market")
        or obj.get("market")
    )
    thesis_class = (
        obj.get("context", {}).get("thesis_class")
        or obj.get("thesis_class")
    )

    if market:
        _require_allowed(market, rulebook["active_markets"], "market")
    if thesis_class:
        _require_allowed(thesis_class, rulebook["allowed_thesis_classes"], "thesis_class")


def validate_campaign_scope(obj: Dict[str, Any], rulebook: Dict[str, Any] | None = None) -> None:
    rulebook = rulebook or load_active_rulebook()
    primitive_families = (
        obj.get("search_definition", {}).get("primitive_families")
        or obj.get("allowed_primitive_families")
        or []
    )
    if primitive_families:
        _require_all_allowed(
            primitive_families,
            rulebook["allowed_primitive_families"],
            "primitive_families",
        )


def validate_experiment_batch(obj: Dict[str, Any], rulebook: Dict[str, Any] | None = None) -> None:
    rulebook = rulebook or load_active_rulebook()
    validate_thesis_scope(obj, rulebook)
    validate_campaign_scope(obj, rulebook)

    runtime_profile = obj.get("runtime_profile", {})
    if runtime_profile and not rulebook["cloud_compute_permissions"].get("allow_training", False):
        raise RulebookValidationError("Cloud training is not allowed by the active rulebook")


def activate_rulebook(source_path: Path) -> Path:
    ensure_runtime_layout()
    data = json.loads(source_path.read_text(encoding="utf-8"))
    ACTIVE_RULEBOOK_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    history_path = RUNTIME_DIR / "history" / f"{data['rulebook_id']}-{data['version']}.json"
    history_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return ACTIVE_RULEBOOK_PATH


def attach_rulebook_ref(obj: Dict[str, Any], rulebook: Dict[str, Any] | None = None) -> Dict[str, Any]:
    rulebook = rulebook or load_active_rulebook()
    result = dict(obj)
    result["rulebook_ref"] = {
        "rulebook_id": rulebook["rulebook_id"],
        "version": rulebook["version"],
    }
    return result
