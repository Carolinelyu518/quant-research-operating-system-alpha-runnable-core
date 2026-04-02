#!/usr/bin/env python3
"""Research priority packet runtime derived from thesis-attention triage."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "research_priority_packet"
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


def _object_path(packet_id: str) -> Path:
    return OBJECTS_DIR / f"{packet_id}.json"


def _history_path(packet_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{packet_id}.{market}.json"


def _registry_path(packet_id: str) -> Path:
    return REGISTRY_DIR / f"{packet_id}.registry.json"


def load_research_priority_packet(packet_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(packet_id)
    if not path.exists():
        raise FileNotFoundError(f"Research priority packet not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _budget_for_entry(entry: Dict[str, Any]) -> int:
    action = entry.get("auto_weight_action")
    state = entry.get("attention_state")
    if state == "spawn_candidate":
        return 4
    if state == "needs_human_review_now":
        return 3
    if state == "needs_human_watch":
        return 2
    if action == "keep_running":
        return 3
    if action == "preserve_or_raise":
        return 2
    if action == "soft_downweight":
        return 1
    return 0


def create_research_priority_packet(
    *,
    market: str,
    thesis_attention_id: str,
    human_attention_queue: List[Dict[str, Any]],
    auto_continue: List[Dict[str, Any]],
    auto_downweight: List[Dict[str, Any]],
) -> Path:
    ensure_runtime_layout()
    packet_id = f"research-priority-{market}-{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}"

    ranked = sorted(
        human_attention_queue + auto_continue,
        key=lambda item: float(item.get("attention_score", 0.0)),
        reverse=True,
    )
    priority_theses: List[Dict[str, Any]] = []
    seen = set()
    rank = 1
    for entry in ranked:
        thesis_id = entry["thesis_id"]
        if thesis_id in seen:
            continue
        seen.add(thesis_id)
        priority_theses.append(
            {
                "thesis_id": thesis_id,
                "alpha_id": entry.get("alpha_id"),
                "priority_rank": rank,
                "compute_budget_units": _budget_for_entry(entry),
                "reason": "; ".join(entry.get("reasons", [])[:3]) or "attention-ranked thesis",
                "attention_state": entry.get("attention_state"),
            }
        )
        rank += 1

    deprioritized_theses = [
        {
            "thesis_id": entry["thesis_id"],
            "alpha_id": entry.get("alpha_id"),
            "reason": "; ".join(entry.get("reasons", [])[:3]) or "auto-downweight recommendation",
            "weight_action": entry.get("auto_weight_action"),
        }
        for entry in auto_downweight
    ]

    payload = {
        "research_priority_packet_id": packet_id,
        "created_at": _now_iso(),
        "status": "recorded",
        "market": market,
        "source_thesis_attention_id": thesis_attention_id,
        "priority_theses": priority_theses,
        "deprioritized_theses": deprioritized_theses,
        "human_attention_backlog_count": len(human_attention_queue),
    }
    _write_json(_object_path(packet_id), payload)
    _write_json(_history_path(packet_id, market), payload)
    _write_json(
        _registry_path(packet_id),
        {
            "research_priority_packet_id": packet_id,
            "market": market,
            "priority_count": len(priority_theses),
            "deprioritized_count": len(deprioritized_theses),
            "human_attention_backlog_count": len(human_attention_queue),
            "created_at": payload["created_at"],
        },
    )
    return _object_path(packet_id)
