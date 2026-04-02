#!/usr/bin/env python3
"""Human attention task runtime for thesis-level review queueing."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "human_attention_task"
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


def _object_path(task_id: str) -> Path:
    return OBJECTS_DIR / f"{task_id}.json"


def _history_path(task_id: str) -> Path:
    return HISTORY_DIR / f"{task_id}.queued.json"


def _registry_path(task_id: str) -> Path:
    return REGISTRY_DIR / f"{task_id}.registry.json"


def create_human_attention_task(entry: Dict[str, Any], *, thesis_attention_id: str) -> Path:
    ensure_runtime_layout()
    thesis_id = entry["thesis_id"]
    alpha_id = entry.get("alpha_id") or "portfolio-gap"
    task_id = f"human-attention-{thesis_id}-{alpha_id}-{thesis_attention_id}"
    payload = {
        "human_attention_task_id": task_id,
        "created_at": _now_iso(),
        "status": "queued",
        "source_thesis_attention_id": thesis_attention_id,
        "thesis_id": thesis_id,
        "alpha_id": entry.get("alpha_id"),
        "priority_band": entry.get("priority_band"),
        "attention_state": entry.get("attention_state"),
        "attention_score": entry.get("attention_score"),
        "review_type": (
            "checkpoint_review"
            if entry.get("human_checkpoint_id")
            else "spawn_review"
            if entry.get("attention_state") == "spawn_candidate"
            else "thesis_watch_review"
        ),
        "checkpoint_id": entry.get("human_checkpoint_id"),
        "recommended_prompt": {
            "question": "Should this thesis line receive bounded human focus now?",
            "focus_points": entry.get("reasons", []),
            "current_refs": entry.get("current_refs", {}),
        },
    }
    _write_json(_object_path(task_id), payload)
    _write_json(_history_path(task_id), payload)
    _write_json(
        _registry_path(task_id),
        {
            "human_attention_task_id": task_id,
            "thesis_id": thesis_id,
            "alpha_id": entry.get("alpha_id"),
            "review_type": payload["review_type"],
            "attention_score": entry.get("attention_score"),
            "created_at": payload["created_at"],
            "status": payload["status"],
        },
    )
    return _object_path(task_id)
