#!/usr/bin/env python3
"""Minimal thesis-population runtime for multi-lineage grouping."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_lineage_runtime import load_alpha_lineage
from market.thesis_priority_state_runtime import latest_thesis_priority_state_for_market


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "thesis_population"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
THESIS_PORTFOLIO_OBJECTS_DIR = ROOT / "market" / "runtime" / "thesis_portfolio" / "objects"
ALPHA_LINEAGE_OBJECTS_DIR = ROOT / "market" / "runtime" / "alpha_lineage" / "objects"
ALPHA_IR_OBJECTS_DIR = ROOT / "market" / "runtime" / "alpha_ir" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _object_path(thesis_population_id: str) -> Path:
    return OBJECTS_DIR / f"{thesis_population_id}.json"


def _history_path(thesis_population_id: str, market: str) -> Path:
    return HISTORY_DIR / f"{thesis_population_id}.{market}.json"


def _registry_path(thesis_population_id: str) -> Path:
    return REGISTRY_DIR / f"{thesis_population_id}.registry.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _latest_thesis_portfolio_for_market(market: str) -> Dict[str, Any] | None:
    if not THESIS_PORTFOLIO_OBJECTS_DIR.exists():
        return None
    portfolios: List[Dict[str, Any]] = []
    for path in THESIS_PORTFOLIO_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("market") == market:
            portfolios.append(payload)
    if not portfolios:
        return None
    portfolios.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return portfolios[0]


def _alpha_irs_for_market(market: str) -> List[Dict[str, Any]]:
    if not ALPHA_IR_OBJECTS_DIR.exists():
        return []
    matches: List[Dict[str, Any]] = []
    for path in ALPHA_IR_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("context", {}).get("market") == market:
            matches.append(payload)
    return matches


def _fallback_portfolio_from_alpha_irs(market: str) -> Dict[str, Any]:
    alpha_irs = _alpha_irs_for_market(market)
    if not alpha_irs:
        raise FileNotFoundError(f"No thesis portfolio or alpha_ir objects found for market {market}")

    theses: List[Dict[str, Any]] = []
    seen = set()
    for obj in alpha_irs:
        thesis_id = obj.get("thesis_id") or obj.get("alpha_id")
        if not thesis_id or thesis_id in seen:
            continue
        seen.add(thesis_id)
        context = obj.get("context", {})
        theses.append(
            {
                "thesis_id": thesis_id,
                "priority_band": "medium",
                "ecology_relevance": "unknown",
                "why_selected": context.get("structural_explanation") or "Seeded from available alpha_ir runtime state.",
            }
        )

    return {
        "thesis_portfolio_id": f"thesis-portfolio-{market}-fallback",
        "market": market,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "theses": theses,
        "rejected_theses": [],
        "linked_rulebook_id": None,
        "fallback_reason": "Built from alpha_ir objects because no thesis_portfolio runtime object exists yet.",
    }


def _lineages_for_market(market: str) -> List[Dict[str, Any]]:
    if not ALPHA_LINEAGE_OBJECTS_DIR.exists():
        return []
    lineages: List[Dict[str, Any]] = []
    for path in ALPHA_LINEAGE_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("market") == market:
            lineages.append(payload)
    return lineages


def _bucket_for_thesis(
    thesis_entry: Dict[str, Any],
    lineages: List[Dict[str, Any]],
    priority_state: Dict[str, Any] | None,
) -> Dict[str, Any]:
    thesis_id = thesis_entry["thesis_id"]
    matched = [lineage for lineage in lineages if lineage.get("thesis_id") == thesis_id]
    elite = 0
    diversity = 0
    for lineage in matched:
        for node in lineage.get("candidate_nodes", []):
            if node.get("status") == "elite_survivor":
                elite += 1
            elif node.get("status") == "diversity_survivor":
                diversity += 1
    raw_priority_band = thesis_entry.get("priority_band")
    effective_priority_band = (
        priority_state.get("effective_priority_band")
        if priority_state
        else raw_priority_band
    )
    return {
        "thesis_id": thesis_id,
        "priority_band": effective_priority_band,
        "portfolio_priority_band": raw_priority_band,
        "effective_priority_band": effective_priority_band,
        "ecology_relevance": thesis_entry.get("ecology_relevance"),
        "why_selected": thesis_entry.get("why_selected"),
        "lineage_ids": [lineage["alpha_lineage_id"] for lineage in matched],
        "root_alpha_ids": [lineage["root_alpha_id"] for lineage in matched],
        "lineage_count": len(matched),
        "elite_survivor_count": elite,
        "diversity_survivor_count": diversity,
        "autospawn_policy": priority_state.get("autospawn_policy") if priority_state else None,
        "compute_budget_units": priority_state.get("compute_budget_units") if priority_state else None,
        "source_attention_state": priority_state.get("source_attention_state") if priority_state else None,
        "priority_state_reason": priority_state.get("source_reason") if priority_state else None,
        "priority_state_applied": bool(priority_state),
        "status": "active" if matched else "portfolio_only",
    }


def _registry_record(obj: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "thesis_population_id": obj["thesis_population_id"],
        "market": obj.get("market"),
        "thesis_portfolio_id": obj.get("thesis_portfolio_id"),
        "thesis_bucket_count": len(obj.get("thesis_buckets", [])),
        "active_lineage_count": sum(bucket.get("lineage_count", 0) for bucket in obj.get("thesis_buckets", [])),
        "missing_thesis_count": len(obj.get("uninstantiated_theses", [])),
        "created_at": obj.get("created_at"),
        "linked_rulebook_id": obj.get("linked_rulebook_id"),
    }


def _write_population(obj: Dict[str, Any]) -> None:
    ensure_runtime_layout()
    population_id = obj["thesis_population_id"]
    market = str(obj.get("market", "unknown"))
    _object_path(population_id).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _history_path(population_id, market).write_text(json.dumps(obj, indent=2), encoding="utf-8")
    _registry_path(population_id).write_text(json.dumps(_registry_record(obj), indent=2), encoding="utf-8")


def build_thesis_population(*, market: str) -> Dict[str, Any]:
    portfolio = _latest_thesis_portfolio_for_market(market) or _fallback_portfolio_from_alpha_irs(market)
    lineages = _lineages_for_market(market)
    latest_priority_state = latest_thesis_priority_state_for_market(market)
    priority_state_map = {
        entry["thesis_id"]: entry
        for entry in (latest_priority_state or {}).get("entries", [])
        if entry.get("thesis_id")
    }
    thesis_buckets = [
        _bucket_for_thesis(entry, lineages, priority_state_map.get(entry["thesis_id"]))
        for entry in portfolio.get("theses", [])
    ]
    uninstantiated = [bucket["thesis_id"] for bucket in thesis_buckets if bucket["lineage_count"] == 0]
    return {
        "thesis_population_id": f"thesis-population-{market}-{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%SZ')}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "recorded",
        "market": market,
        "thesis_portfolio_id": portfolio.get("thesis_portfolio_id"),
        "thesis_buckets": thesis_buckets,
        "rejected_theses": portfolio.get("rejected_theses", []),
        "uninstantiated_theses": uninstantiated,
        "linked_thesis_priority_state_id": (latest_priority_state or {}).get("thesis_priority_state_id"),
        "population_notes": [
            "This first thesis population groups active lineages under the latest thesis portfolio for one market.",
            "Priority state writeback can override raw portfolio priority so triage affects downstream autospawn behavior.",
            "Current scope is market-local and lineage-based; later versions can support cross-market and cross-portfolio survivor tournaments.",
        ],
        "linked_rulebook_id": portfolio.get("linked_rulebook_id"),
    }


def create_thesis_population(*, market: str) -> Path:
    obj = build_thesis_population(market=market)
    _write_population(obj)
    return _object_path(obj["thesis_population_id"])


def load_thesis_population(thesis_population_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(thesis_population_id)
    if not path.exists():
        raise FileNotFoundError(f"Thesis population not found: {path}")
    return _read_json(path)
