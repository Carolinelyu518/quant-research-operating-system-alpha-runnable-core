#!/usr/bin/env python3
"""Human-attention triage over thesis populations."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.council_scorecard_runtime import load_council_scorecard
from market.human_review_checkpoint_runtime import (
    latest_open_checkpoint_for_alpha,
    latest_rejected_checkpoint_for_alpha,
)
from market.operator_scorecard_runtime import load_operator_scorecard
from market.qualification_verdict_runtime import load_qualification_verdict
from market.selection_round_runtime import load_selection_round
from market.thesis_population_runtime import (
    build_thesis_population,
    load_thesis_population,
)


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "thesis_attention"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
WORKCELL_DIR = ROOT / "market" / "runtime" / "workcell"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _object_path(attention_id: str) -> Path:
    return OBJECTS_DIR / f"{attention_id}.json"


def _history_path(attention_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{attention_id}.{market}.json"


def _registry_path(attention_id: str) -> Path:
    return REGISTRY_DIR / f"{attention_id}.registry.json"


def _write_attention(obj: Dict[str, Any]) -> None:
    attention_id = obj["thesis_attention_id"]
    market = obj.get("market", "unknown")
    payload = json.dumps(obj, indent=2)
    _object_path(attention_id).write_text(payload, encoding="utf-8")
    _history_path(attention_id, market).write_text(payload, encoding="utf-8")
    _registry_path(attention_id).write_text(
        json.dumps(
            {
                "thesis_attention_id": attention_id,
                "market": market,
                "thesis_population_id": obj.get("thesis_population_id"),
                "human_attention_count": len(obj.get("human_attention_queue", [])),
                "auto_continue_count": len(obj.get("auto_continue", [])),
                "auto_downweight_count": len(obj.get("auto_downweight", [])),
                "created_at": obj.get("created_at"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def _workcell_progress(alpha_id: str) -> Dict[str, Any] | None:
    path = WORKCELL_DIR / alpha_id / "workcell_progress.json"
    if not path.exists():
        return None
    return _read_json(path)


def _maybe_load_scorecards(alpha_id: str) -> Dict[str, Any]:
    try:
        council = load_council_scorecard(f"council-scorecard-{alpha_id}")
    except FileNotFoundError:
        council = None
    try:
        operator = load_operator_scorecard(f"operator-scorecard-{alpha_id}")
    except FileNotFoundError:
        operator = None
    return {"council": council, "operator": operator}


def _rolling_confidence(entries: List[Dict[str, Any]], key: str) -> float:
    if not entries:
        return 0.0
    values = [float(entry.get(key, entry.get("current_weight", 0.0)) or 0.0) for entry in entries[:3]]
    return round(sum(values) / max(1, len(values)), 3)


def _priority_weight(priority_band: str | None) -> float:
    return {
        "high": 0.8,
        "medium": 0.45,
        "low": 0.15,
    }.get(priority_band or "", 0.2)


def _classify_bucket(bucket: Dict[str, Any]) -> Dict[str, Any]:
    priority_band = bucket.get("priority_band")
    alpha_ids = bucket.get("root_alpha_ids", [])
    if not alpha_ids:
        attention_score = _priority_weight(priority_band)
        attention_state = "spawn_candidate" if priority_band in {"high", "medium"} else "auto_downweight"
        auto_weight_action = "soft_downweight" if priority_band in {"high", "medium"} else "hard_downweight"
        return {
            "thesis_id": bucket["thesis_id"],
            "alpha_id": None,
            "priority_band": priority_band,
            "attention_score": round(attention_score, 3),
            "attention_state": attention_state,
            "auto_weight_action": auto_weight_action,
            "reasons": [
                "thesis exists in portfolio but no active lineage is instantiated",
            ],
            "source_bucket": {
                "lineage_count": bucket.get("lineage_count", 0),
                "elite_survivor_count": bucket.get("elite_survivor_count", 0),
                "diversity_survivor_count": bucket.get("diversity_survivor_count", 0),
            },
        }

    alpha_id = alpha_ids[0]
    workcell = _workcell_progress(alpha_id)
    refs = (workcell or {}).get("current_object_refs", {})
    checkpoint = latest_open_checkpoint_for_alpha(alpha_id)
    rejected_checkpoint = latest_rejected_checkpoint_for_alpha(alpha_id)
    scorecards = _maybe_load_scorecards(alpha_id)
    council = scorecards["council"]
    operator = scorecards["operator"]
    selection = None
    verdict = None
    if refs.get("selection_round_id"):
        try:
            selection = load_selection_round(refs["selection_round_id"])
        except FileNotFoundError:
            selection = None
    if refs.get("qualification_verdict_id"):
        try:
            verdict = load_qualification_verdict(refs["qualification_verdict_id"])
        except FileNotFoundError:
            verdict = None

    attention_score = _priority_weight(priority_band)
    reasons: List[str] = []
    if checkpoint:
        attention_score += 1.8
        reasons.append("open human checkpoint is waiting")
        if checkpoint.get("strictness_profile", {}).get("level") == "strict":
            attention_score += 0.4
            reasons.append("checkpoint strictness is high")
    if rejected_checkpoint:
        attention_score += 0.8
        reasons.append("recent rejection indicates this branch is unstable")
    if refs.get("experiment_batch_id", "").find("-repl") != -1:
        attention_score += 0.6
        reasons.append("current branch is already a replacement descendant")
    if selection:
        generation = int(selection.get("generation", 0))
        if generation >= 5:
            attention_score += 0.35
            reasons.append("branch is in late descendant generations")
        if int(selection.get("population_size", 0) or 0) <= 1:
            attention_score += 0.15
            reasons.append("selection diversity is low")
    if bucket.get("elite_survivor_count", 0) > 0:
        attention_score += 0.25
        reasons.append("thesis still has elite survivor support")
    if verdict and verdict.get("status") == "rerun_with_constraints":
        attention_score += 0.2
        reasons.append("latest verdict still requires bounded rerun")
    if verdict and verdict.get("status") == "reject":
        attention_score -= 0.7
        reasons.append("latest verdict is a reject signal")

    council_conf = _rolling_confidence((council or {}).get("roles", []), "rolling_weight")
    operator_conf = _rolling_confidence((operator or {}).get("operators", []), "rolling_weight")
    if council_conf >= 1.2:
        attention_score += 0.15
        reasons.append("council confidence remains strong")
    if operator_conf >= 1.05:
        attention_score += 0.15
        reasons.append("operator confidence remains strong")
    if council_conf < 0.95 and operator_conf < 0.95 and not checkpoint:
        attention_score -= 0.3
        reasons.append("both council and operator confidence have softened")

    if checkpoint:
        attention_state = "needs_human_review_now"
    elif attention_score >= 1.55:
        attention_state = "needs_human_watch"
    elif attention_score >= 0.9:
        attention_state = "watch_briefly"
    else:
        attention_state = "auto_continue"

    if not checkpoint and bucket.get("elite_survivor_count", 0) == 0 and (selection and int(selection.get("generation", 0)) >= 3):
        auto_weight_action = "soft_downweight"
        reasons.append("no elite survivor remains after multiple generations")
    elif verdict and verdict.get("status") == "reject" and not checkpoint:
        auto_weight_action = "hard_downweight"
        reasons.append("rejected branch has no active review path")
    elif attention_state == "auto_continue":
        auto_weight_action = "keep_running"
    else:
        auto_weight_action = "preserve_or_raise"

    return {
        "thesis_id": bucket["thesis_id"],
        "alpha_id": alpha_id,
        "priority_band": priority_band,
        "attention_score": round(attention_score, 3),
        "attention_state": attention_state,
        "auto_weight_action": auto_weight_action,
        "reasons": reasons,
        "source_bucket": {
            "lineage_count": bucket.get("lineage_count", 0),
            "elite_survivor_count": bucket.get("elite_survivor_count", 0),
            "diversity_survivor_count": bucket.get("diversity_survivor_count", 0),
        },
        "current_refs": refs,
        "human_checkpoint_id": checkpoint.get("checkpoint_id") if checkpoint else None,
        "strictness_level": checkpoint.get("strictness_profile", {}).get("level") if checkpoint else None,
        "rejected_checkpoint_id": rejected_checkpoint.get("checkpoint_id") if rejected_checkpoint else None,
        "council_confidence": council_conf,
        "operator_confidence": operator_conf,
    }


def build_thesis_attention(*, market: str, thesis_population_id: str | None = None) -> Dict[str, Any]:
    thesis_population = load_thesis_population(thesis_population_id) if thesis_population_id else build_thesis_population(market=market)
    entries = [_classify_bucket(bucket) for bucket in thesis_population.get("thesis_buckets", [])]
    entries.sort(key=lambda item: item.get("attention_score", 0.0), reverse=True)

    human_attention_queue = [
        entry for entry in entries if entry.get("attention_state") in {"needs_human_review_now", "needs_human_watch", "spawn_candidate"}
    ]
    human_attention_ids = {
        (entry.get("thesis_id"), entry.get("alpha_id")) for entry in human_attention_queue
    }
    auto_continue = [
        entry for entry in entries if entry.get("attention_state") in {"watch_briefly", "auto_continue"} and entry.get("auto_weight_action") == "keep_running"
    ]
    auto_downweight = [
        entry
        for entry in entries
        if entry.get("auto_weight_action") in {"soft_downweight", "hard_downweight"}
        and (entry.get("thesis_id"), entry.get("alpha_id")) not in human_attention_ids
    ]

    return {
        "thesis_attention_id": f"thesis-attention-{market}-{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}",
        "created_at": _now_iso(),
        "status": "recorded",
        "market": market,
        "thesis_population_id": thesis_population.get("thesis_population_id"),
        "human_attention_queue": human_attention_queue,
        "auto_continue": auto_continue,
        "auto_downweight": auto_downweight,
        "triage_notes": [
            "This runtime decides which thesis lines deserve bounded human attention versus automatic continuation.",
            "Human attention is reserved for pending checkpoints, late-generation fragile branches, replacement branches, and portfolio gaps.",
            "Auto-downweight is only a recommendation layer for now; it does not yet mutate thesis weights or capital directly.",
            "A thesis already escalated to the human queue is not simultaneously emitted as an automatic downweight action.",
        ],
    }


def create_thesis_attention(*, market: str, thesis_population_id: str | None = None) -> Path:
    ensure_runtime_layout()
    obj = build_thesis_attention(market=market, thesis_population_id=thesis_population_id)
    _write_attention(obj)
    return _object_path(obj["thesis_attention_id"])


def load_thesis_attention(thesis_attention_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(thesis_attention_id)
    if not path.exists():
        raise FileNotFoundError(f"Thesis attention object not found: {path}")
    return _read_json(path)
