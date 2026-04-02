#!/usr/bin/env python3
"""Minimal runtime for council-round and thesis-portfolio objects."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime"

COUNCIL_ROUND_DIR = RUNTIME_DIR / "council_round"
THESIS_PORTFOLIO_DIR = RUNTIME_DIR / "thesis_portfolio"


def _ensure_layout(base: Path) -> None:
    (base / "objects").mkdir(parents=True, exist_ok=True)
    (base / "history").mkdir(parents=True, exist_ok=True)
    (base / "registry").mkdir(parents=True, exist_ok=True)


def _write_object(base: Path, object_id: str, status_key: str, obj: Dict[str, Any]) -> Path:
    _ensure_layout(base)
    status = obj.get(status_key, "draft")
    object_path = base / "objects" / f"{object_id}.json"
    history_path = base / "history" / f"{object_id}.{str(status).replace('/', '_')}.json"
    registry_path = base / "registry" / f"{object_id}.registry.json"
    object_path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    history_path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry_path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    return object_path


def create_council_round(
    *,
    round_type: str,
    alpha_scope: List[str],
    input_packets: List[str],
    participating_roles: List[str],
    dominant_frame: str,
    debate_focus: List[str],
    outputs: List[str],
    linked_rulebook_id: str | None,
) -> Path:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    council_round_id = f"council-round-{round_type}-{now}"
    obj = {
        "council_round_id": council_round_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "round_type": round_type,
        "status": "recorded",
        "alpha_scope": alpha_scope,
        "input_packets": input_packets,
        "participating_roles": participating_roles,
        "dominant_frame": dominant_frame,
        "debate_focus": debate_focus,
        "outputs": outputs,
        "linked_rulebook_id": linked_rulebook_id,
    }
    return _write_object(COUNCIL_ROUND_DIR, council_round_id, "status", obj)


def create_thesis_portfolio(
    *,
    market: str,
    theses: List[Dict[str, Any]],
    rejected_theses: List[Dict[str, Any]],
    linked_rulebook_id: str | None,
) -> Path:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    thesis_portfolio_id = f"thesis-portfolio-{market}-{now}"
    obj = {
        "thesis_portfolio_id": thesis_portfolio_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "market": market,
        "theses": theses,
        "rejected_theses": rejected_theses,
        "linked_rulebook_id": linked_rulebook_id,
    }
    return _write_object(THESIS_PORTFOLIO_DIR, thesis_portfolio_id, "status", obj)
