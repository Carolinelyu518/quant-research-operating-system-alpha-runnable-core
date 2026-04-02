#!/usr/bin/env python3
"""Bootstrap runtime for bounded council memory packets."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.council_runtime import COUNCIL_ROUND_DIR, THESIS_PORTFOLIO_DIR
from market.learning_record_runtime import load_learning_record
from market.retro_packet_runtime import load_retro_packet
from market.rulebook_runtime import load_active_rulebook


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "council_memory_packet"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
LEARNING_OBJECTS_DIR = ROOT / "market" / "runtime" / "learning_record" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _object_path(packet_id: str) -> Path:
    return OBJECTS_DIR / f"{packet_id}.json"


def _history_path(packet_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{packet_id}.{market}.json"


def _registry_path(packet_id: str) -> Path:
    return REGISTRY_DIR / f"{packet_id}.registry.json"


def _latest_object_matching(base: Path, predicate) -> Dict[str, Any] | None:
    objects_dir = base / "objects"
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if predicate(payload):
            matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def _latest_council_round(alpha_id: str) -> Dict[str, Any] | None:
    return _latest_object_matching(COUNCIL_ROUND_DIR, lambda obj: alpha_id in obj.get("alpha_scope", []))


def _latest_thesis_portfolio(market: str, thesis_id: str) -> Dict[str, Any] | None:
    def _matches(obj: Dict[str, Any]) -> bool:
        if obj.get("market") != market:
            return False
        thesis_ids = [entry.get("thesis_id") for entry in obj.get("theses", [])]
        rejected_ids = [entry.get("thesis_id") for entry in obj.get("rejected_theses", [])]
        return thesis_id in thesis_ids or thesis_id in rejected_ids

    return _latest_object_matching(THESIS_PORTFOLIO_DIR, _matches)


def _latest_learning_record(alpha_id: str) -> Dict[str, Any] | None:
    if not LEARNING_OBJECTS_DIR.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in LEARNING_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def _relevant_episodes(alpha_id: str, market: str, thesis_id: str) -> List[Dict[str, Any]]:
    episodes: List[Dict[str, Any]] = []
    council_round = _latest_council_round(alpha_id)
    if council_round:
        episodes.append(
            {
                "episode_id": council_round["council_round_id"],
                "episode_type": "council_round",
                "relevance_score": 0.95,
                "summary": "Most recent framing-aware council round for this alpha.",
                "why_recalled": "Same alpha scope and current decision context.",
            }
        )
    thesis_portfolio = _latest_thesis_portfolio(market, thesis_id)
    if thesis_portfolio:
        episodes.append(
            {
                "episode_id": thesis_portfolio["thesis_portfolio_id"],
                "episode_type": "thesis_portfolio",
                "relevance_score": 0.83,
                "summary": "Latest market thesis portfolio containing this thesis family.",
                "why_recalled": "Current thesis belongs to the same market portfolio and should be compared against peer theses.",
            }
        )
    return episodes


def _durable_lessons(alpha_id: str) -> List[Dict[str, Any]]:
    learning = _latest_learning_record(alpha_id)
    if not learning:
        return []
    return [
        {
            "learning_record_id": learning["learning_record_id"],
            "lesson_type": learning.get("learning_type"),
            "summary": learning.get("learning_summary"),
            "confidence": learning.get("confidence"),
        }
    ]


def _associative_links(alpha_obj: Dict[str, Any], retro: Dict[str, Any] | None) -> List[Dict[str, Any]]:
    if not retro:
        return []
    target_regime = alpha_obj.get("context", {}).get("target_regime", [])
    activation_reason = "same ecology signature"
    if target_regime:
        activation_reason = f"same regime family: {', '.join(target_regime[:3])}"
    return [
        {
            "memory_link_id": f"memory-link-{alpha_obj['alpha_id']}-001",
            "link_type": "failure_to_current_thesis",
            "source_ref": retro["retro_packet_id"],
            "target_ref": alpha_obj["alpha_id"],
            "activation_reason": activation_reason,
        }
    ]


def _active_unresolved_questions(alpha_obj: Dict[str, Any], retro: Dict[str, Any] | None) -> List[Dict[str, Any]]:
    questions: List[Dict[str, Any]] = []
    if not retro:
        return questions
    watchpoints = retro.get("retrospective", {}).get("watchpoints", [])
    for idx, item in enumerate(watchpoints[:5], start=1):
        questions.append(
            {
                "issue_id": f"uq-{alpha_obj['alpha_id']}-{idx:03d}",
                "status": "open",
                "question": item,
                "required_evidence": [
                    "fresh qualification evidence",
                    "next generation search outcome",
                ],
            }
        )
    return questions


def _memory_mask_out(retro: Dict[str, Any] | None) -> List[str]:
    if not retro:
        return []
    candidates = retro.get("learning_candidates", [])
    masks: List[str] = []
    if any("naive continuation" in item.lower() for item in candidates):
        masks.append("naive continuation narratives unsupported by recent truth-loop evidence")
    return masks


def build_council_memory_packet(alpha_id: str) -> Dict[str, Any]:
    alpha_obj = load_alpha_ir(alpha_id)
    rulebook = load_active_rulebook()
    retro = None
    try:
        retro = load_retro_packet(f"retro-{alpha_id}")
    except FileNotFoundError:
        retro = None

    market = alpha_obj.get("context", {}).get("market")
    thesis_id = alpha_obj.get("thesis_id")

    return {
        "council_memory_packet_id": f"council-memory-{market}-{_now_tag()}",
        "created_at": _now_iso(),
        "market": market,
        "alpha_scope": [alpha_id],
        "relevant_episodes": _relevant_episodes(alpha_id, market, thesis_id),
        "durable_lessons": _durable_lessons(alpha_id),
        "associative_links": _associative_links(alpha_obj, retro),
        "active_unresolved_questions": _active_unresolved_questions(alpha_obj, retro),
        "mask_out": _memory_mask_out(retro),
        "linked_rulebook_id": rulebook.get("rulebook_id"),
    }


def create_council_memory_packet(alpha_id: str) -> Path:
    ensure_runtime_layout()
    obj = build_council_memory_packet(alpha_id)
    packet_id = obj["council_memory_packet_id"]
    _object_path(packet_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(packet_id, obj.get("market", "unknown")).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "council_memory_packet_id": packet_id,
        "market": obj.get("market"),
        "alpha_scope": obj.get("alpha_scope", []),
        "episode_count": len(obj.get("relevant_episodes", [])),
        "lesson_count": len(obj.get("durable_lessons", [])),
        "unresolved_count": len(obj.get("active_unresolved_questions", [])),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }
    _registry_path(packet_id).write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return _object_path(packet_id)


def load_council_memory_packet(packet_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(packet_id)
    if not path.exists():
        raise FileNotFoundError(f"Council memory packet not found: {path}")
    return _read_json(path)
