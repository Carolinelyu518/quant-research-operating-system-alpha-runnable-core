#!/usr/bin/env python3
"""Applied thesis priority state derived from research priority packets."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.research_priority_runtime import load_research_priority_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "thesis_priority_state"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(state_id: str) -> Path:
    return OBJECTS_DIR / f"{state_id}.json"


def _history_path(state_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{state_id}.{market}.json"


def _registry_path(state_id: str) -> Path:
    return REGISTRY_DIR / f"{state_id}.registry.json"


def load_thesis_priority_state(state_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(state_id)
    if not path.exists():
        raise FileNotFoundError(f"Thesis priority state not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _effective_band_from_budget(budget: int) -> str:
    if budget >= 3:
        return "high"
    if budget == 2:
        return "medium"
    if budget == 1:
        return "low"
    return "paused"


def _autospawn_policy_from_budget(budget: int) -> str:
    if budget >= 3:
        return "allow"
    if budget == 2:
        return "throttle"
    if budget == 1:
        return "manual_only"
    return "block"


def apply_research_priority_packet(packet_id: str) -> Path:
    ensure_runtime_layout()
    packet = load_research_priority_packet(packet_id)
    market = packet["market"]
    state_id = f"thesis-priority-state-{market}-{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}"

    entries: List[Dict[str, Any]] = []
    seen = set()
    for thesis in packet.get("priority_theses", []):
        thesis_id = thesis["thesis_id"]
        seen.add(thesis_id)
        budget = int(thesis.get("compute_budget_units", 0))
        entries.append(
            {
                "thesis_id": thesis_id,
                "alpha_id": thesis.get("alpha_id"),
                "effective_priority_band": _effective_band_from_budget(budget),
                "autospawn_policy": _autospawn_policy_from_budget(budget),
                "compute_budget_units": budget,
                "source_attention_state": thesis.get("attention_state"),
                "source_reason": thesis.get("reason"),
            }
        )

    for thesis in packet.get("deprioritized_theses", []):
        thesis_id = thesis["thesis_id"]
        if thesis_id in seen:
            continue
        weight_action = thesis.get("weight_action")
        effective_priority_band = "low" if weight_action == "soft_downweight" else "paused"
        autospawn_policy = "manual_only" if weight_action == "soft_downweight" else "block"
        entries.append(
            {
                "thesis_id": thesis_id,
                "alpha_id": thesis.get("alpha_id"),
                "effective_priority_band": effective_priority_band,
                "autospawn_policy": autospawn_policy,
                "compute_budget_units": 1 if weight_action == "soft_downweight" else 0,
                "source_attention_state": "downweighted",
                "source_reason": thesis.get("reason"),
            }
        )

    payload = {
        "thesis_priority_state_id": state_id,
        "created_at": _now_iso(),
        "status": "applied",
        "market": market,
        "source_research_priority_packet_id": packet["research_priority_packet_id"],
        "entries": entries,
    }
    _write_json(_object_path(state_id), payload)
    _write_json(_history_path(state_id, market), payload)
    _write_json(
        _registry_path(state_id),
        {
            "thesis_priority_state_id": state_id,
            "market": market,
            "entry_count": len(entries),
            "source_research_priority_packet_id": packet["research_priority_packet_id"],
            "created_at": payload["created_at"],
        },
    )
    return _object_path(state_id)


def latest_thesis_priority_state_for_market(market: str) -> Dict[str, Any] | None:
    ensure_runtime_layout()
    matches: List[Dict[str, Any]] = []
    for path in OBJECTS_DIR.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("market") == market:
            matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]
