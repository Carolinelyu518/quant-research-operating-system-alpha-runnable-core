#!/usr/bin/env python3
"""Lightweight context continuity digest for long-lived alpha discussions."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.rulebook_runtime import load_active_rulebook


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "context_digest"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
WORKCELL_DIR = ROOT / "market" / "runtime" / "workcell"
MARKET_RUNTIME_DIR = ROOT / "market" / "runtime"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _object_path(digest_id: str) -> Path:
    return OBJECTS_DIR / f"{digest_id}.json"


def _registry_path(digest_id: str) -> Path:
    return REGISTRY_DIR / f"{digest_id}.registry.json"


def _history_path(digest_id: str, alpha_status: str) -> Path:
    safe_status = alpha_status.replace("/", "_")
    return HISTORY_DIR / f"{digest_id}.{safe_status}.json"


def _latest_runtime_object_id(runtime_name: str, alpha_id: str) -> str | None:
    objects_dir = MARKET_RUNTIME_DIR / runtime_name / "objects"
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, str]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") != alpha_id and payload.get("source_alpha_id") != alpha_id:
            continue
        matches.append(
            {
                "id": path.stem,
                "created_at": payload.get("created_at", ""),
            }
        )
    if not matches:
        return None
    matches.sort(key=lambda item: item["created_at"], reverse=True)
    return matches[0]["id"]


def _load_workcell_file(alpha_id: str, filename: str) -> Dict[str, Any] | None:
    path = WORKCELL_DIR / alpha_id / filename
    if not path.exists():
        return None
    return _read_json(path)


def _resolved_decisions(alpha_obj: Dict[str, Any]) -> List[str]:
    promotion = alpha_obj.get("promotion", {})
    decisions: List[str] = []
    if promotion.get("qualification_verdict"):
        decisions.append(f"qualification_verdict={promotion['qualification_verdict']}")
    if promotion.get("asset_state"):
        decisions.append(f"asset_state={promotion['asset_state']}")
    if promotion.get("capital_state"):
        decisions.append(f"capital_state={promotion['capital_state']}")
    return decisions


def _remaining_watchpoints(alpha_obj: Dict[str, Any]) -> List[str]:
    falsification_results = alpha_obj.get("evidence", {}).get("falsification_results", {})
    if isinstance(falsification_results, dict):
        return falsification_results.get("remaining_watchpoints", [])
    if isinstance(falsification_results, list):
        return [str(item) for item in falsification_results]
    return []


def _open_questions(alpha_obj: Dict[str, Any], workcell_progress: Dict[str, Any] | None) -> List[str]:
    questions: List[str] = []
    risks = _remaining_watchpoints(alpha_obj)
    for item in risks:
        questions.append(f"How should we handle watchpoint: {item}?")
    if workcell_progress and workcell_progress.get("next_recommended_action"):
        questions.append(f"What is the cleanest bounded path to: {workcell_progress['next_recommended_action']}?")
    return questions[:6]


def _retrieval_tags(alpha_obj: Dict[str, Any]) -> List[str]:
    context = alpha_obj.get("context", {})
    tags: List[str] = []
    for value in [
        context.get("market"),
        context.get("thesis_class"),
        context.get("ecology_priority"),
    ]:
        if value:
            tags.append(str(value))
    tags.extend(context.get("target_regime", []))
    tags.extend(alpha_obj.get("search_definition", {}).get("input_signal_axes", []))
    deduped: List[str] = []
    seen = set()
    for item in tags:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped[:12]


def build_context_digest(alpha_id: str) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    rulebook = load_active_rulebook()
    workcell_progress = _load_workcell_file(alpha_id, "workcell_progress.json")
    session_handoff = _load_workcell_file(alpha_id, "session_handoff.json")
    learning_record_id = _latest_runtime_object_id("learning_record", alpha_id)

    context = alpha_obj.get("context", {})
    search_definition = alpha_obj.get("search_definition", {})
    evidence = alpha_obj.get("evidence", {})
    promotion = alpha_obj.get("promotion", {})

    digest_id = f"context-digest-{alpha_id}"
    canonical_refs = {
        "rulebook_id": rulebook.get("rulebook_id"),
        "alpha_id": alpha_id,
        "experiment_batch_id": _latest_runtime_object_id("experiment_batch", alpha_id),
        "qualification_packet_id": _latest_runtime_object_id("qualification_packet", alpha_id),
        "qualification_verdict_id": _latest_runtime_object_id("qualification_verdict", alpha_id),
        "alpha_asset_id": _latest_runtime_object_id("alpha_asset", alpha_id),
        "capital_decision_id": _latest_runtime_object_id("capital_decision", alpha_id),
        "retro_packet_id": _latest_runtime_object_id("retro_packet", alpha_id),
        "selection_round_id": _latest_runtime_object_id("selection_round", alpha_id),
        "operator_scorecard_id": _latest_runtime_object_id("operator_scorecard", alpha_id),
        "council_scorecard_id": _latest_runtime_object_id("council_scorecard", alpha_id),
        "learning_record_id": learning_record_id,
    }

    digest = {
        "context_digest_id": digest_id,
        "alpha_id": alpha_id,
        "created_at": _now_iso(),
        "digest_scope": "alpha_workcell_resume",
        "alpha_status": alpha_obj.get("status"),
        "linked_rulebook_id": rulebook.get("rulebook_id"),
        "canonical_refs": {k: v for k, v in canonical_refs.items() if v},
        "current_thesis": {
            "thesis_id": alpha_obj.get("thesis_id"),
            "market": context.get("market"),
            "thesis_class": context.get("thesis_class"),
            "structural_explanation": context.get("structural_explanation"),
            "why_now": context.get("why_now"),
            "target_regime": context.get("target_regime", []),
            "ecology_priority": context.get("ecology_priority"),
        },
        "current_search_posture": {
            "primitive_families": search_definition.get("primitive_families", []),
            "input_signal_axes": search_definition.get("input_signal_axes", []),
            "state_modeling_hint": "enabled" if "market_ecology" in search_definition.get("input_signal_axes", []) else "disabled",
        },
        "resolved_decisions": _resolved_decisions(alpha_obj),
        "open_questions": _open_questions(alpha_obj, workcell_progress),
        "active_risks": _remaining_watchpoints(alpha_obj),
        "next_action": (
            session_handoff.get("next_recommended_action")
            if session_handoff
            else workcell_progress.get("next_recommended_action") if workcell_progress else None
        ),
        "resume_brief": (
            f"{alpha_id} is currently {alpha_obj.get('status')}. "
            f"The active ecological frame is {context.get('ecology_priority', 'normal')}. "
            f"Resume from the bounded next action rather than reopening the whole thesis."
        ),
        "retrieval_tags": _retrieval_tags(alpha_obj),
        "source_sidecars": {
            "workcell_progress": bool(workcell_progress),
            "session_handoff": bool(session_handoff),
            "learning_record": bool(learning_record_id),
        },
        "promotion_snapshot": {
            "qualification_verdict": promotion.get("qualification_verdict"),
            "asset_state": promotion.get("asset_state"),
            "capital_state": promotion.get("capital_state"),
        },
    }
    return digest


def write_context_digest(alpha_id: str) -> Path:
    ensure_runtime_layout()
    obj = build_context_digest(alpha_id)
    digest_id = obj["context_digest_id"]
    _object_path(digest_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(digest_id, obj.get("alpha_status", "unknown")).write_text(
        json.dumps(obj, indent=2),
        encoding="utf-8",
    )
    registry = {
        "context_digest_id": digest_id,
        "alpha_id": alpha_id,
        "alpha_status": obj.get("alpha_status"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
        "next_action": obj.get("next_action"),
        "created_at": obj.get("created_at"),
    }
    _registry_path(digest_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return _object_path(digest_id)


def load_context_digest(digest_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(digest_id)
    if not path.exists():
        raise FileNotFoundError(f"Context digest not found: {path}")
    return _read_json(path)
