#!/usr/bin/env python3
"""Dispatch thesis-attention triage into concrete human and priority objects."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.human_attention_task_runtime import create_human_attention_task
from market.research_priority_runtime import create_research_priority_packet
from market.thesis_attention_runtime import load_thesis_attention
from market.thesis_priority_state_runtime import apply_research_priority_packet


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "thesis_attention_dispatch"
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


def _object_path(dispatch_id: str) -> Path:
    return OBJECTS_DIR / f"{dispatch_id}.json"


def _history_path(dispatch_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{dispatch_id}.{market}.json"


def _registry_path(dispatch_id: str) -> Path:
    return REGISTRY_DIR / f"{dispatch_id}.registry.json"


def dispatch_thesis_attention(thesis_attention_id: str) -> Path:
    ensure_runtime_layout()
    attention = load_thesis_attention(thesis_attention_id)
    market = attention["market"]
    human_queue = attention.get("human_attention_queue", [])
    auto_continue = attention.get("auto_continue", [])
    auto_downweight = attention.get("auto_downweight", [])

    human_task_paths: List[str] = []
    for entry in human_queue:
        human_task_paths.append(str(create_human_attention_task(entry, thesis_attention_id=thesis_attention_id)))

    research_priority_path = create_research_priority_packet(
        market=market,
        thesis_attention_id=thesis_attention_id,
        human_attention_queue=human_queue,
        auto_continue=auto_continue,
        auto_downweight=auto_downweight,
    )
    thesis_priority_state_path = apply_research_priority_packet(Path(research_priority_path).stem)

    dispatch_id = f"thesis-attention-dispatch-{market}-{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}"
    payload = {
        "thesis_attention_dispatch_id": dispatch_id,
        "created_at": _now_iso(),
        "status": "dispatched",
        "market": market,
        "source_thesis_attention_id": thesis_attention_id,
        "human_attention_task_paths": human_task_paths,
        "research_priority_packet_path": str(research_priority_path),
        "thesis_priority_state_path": str(thesis_priority_state_path),
        "dispatch_summary": {
            "human_attention_count": len(human_task_paths),
            "auto_continue_count": len(auto_continue),
            "auto_downweight_count": len(auto_downweight),
        },
    }
    _write_json(_object_path(dispatch_id), payload)
    _write_json(_history_path(dispatch_id, market), payload)
    _write_json(
        _registry_path(dispatch_id),
        {
            "thesis_attention_dispatch_id": dispatch_id,
            "market": market,
            "source_thesis_attention_id": thesis_attention_id,
            "human_attention_count": len(human_task_paths),
            "thesis_priority_state_id": Path(thesis_priority_state_path).stem,
            "created_at": payload["created_at"],
            "status": payload["status"],
        },
    )
    return _object_path(dispatch_id)
