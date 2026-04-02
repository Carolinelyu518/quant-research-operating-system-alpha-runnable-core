#!/usr/bin/env python3
"""Minimal thesis auto-spawn runtime for new research tracks."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Dict, List

from market.alpha_ir_runtime import create_alpha_ir
from market.thesis_population_runtime import load_thesis_population
from market.workcell_harness_runtime import initialize_workcell


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "thesis_spawn"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
ALPHA_OBJECTS_DIR = ROOT / "market" / "runtime" / "alpha_ir" / "objects"


THESIS_TEMPLATE_CATALOG: Dict[str, Dict[str, Any]] = {
    "thesis-funding-basis-mean-reversion": {
        "campaign_slug": "funding-basis-q2",
        "context": {
            "market_scope": ["BTC-PERP", "ETH-PERP"],
            "thesis_class": "funding_basis_distortion",
            "structural_explanation": "Extreme funding and basis dislocations can mean-revert after leverage crowding and forced carry unwind.",
            "why_now": "Funding and basis distortions remain a clean proxy for crowded leverage that can unwind after harvest activity.",
            "target_regime": ["leveraged_crowding", "basis_distortion", "harvest_active"],
        },
        "search_definition": {
            "primitive_families": [
                "derivatives_structure",
                "price_transforms",
                "venue_fragmentation",
                "ecology_state_features",
            ],
            "label_family": "carry_unwind_reversal",
            "horizon_family": "intra_day_to_two_day",
            "candidate_family": "funding_basis_mean_reversion_family",
            "portfolio_template": "ecology_gated_relative_value",
            "bounded_search_space": {
                "assets": ["BTC-PERP", "ETH-PERP"],
                "venues": ["binance", "bybit", "okx"],
                "holding_windows": ["30m", "4h", "1d", "2d"],
            },
        },
        "constraints": {
            "turnover_expectation": "medium",
            "cost_assumptions": {"fees_bps": 5, "slippage_model": "venue_depth_aware"},
            "liquidity_assumptions": {"min_depth_usd": 750000, "avoid_thin_hours": True},
            "tradability_story": "Only trade when basis and funding dislocations appear across more than one venue and after obvious harvest sweeps.",
            "skeptic_constraints": [
                "reject if edge only exists around one exchange funding print",
                "reject if carry unwind signal disappears after realistic execution costs",
            ],
            "rejection_triggers": [
                "signal_is_single_venue_artifact",
                "oos_decay_after_event_blackout",
                "paper_live_divergence_is_structural",
            ],
        },
        "modeling": {
            "feature_set": [
                "funding_zscore",
                "basis_gap",
                "oi_acceleration",
                "cross_exchange_basis_dispersion",
            ],
            "label_spec": "forward_4h_to_1d_basis_normalization_return",
            "model_family": "tree_boosting",
            "model_config": {"max_depth": 4, "n_estimators": 240},
            "portfolio_logic": "rank_and_gate_by_dislocation_state",
        },
    },
    "thesis-liquidation-cascade-exhaustion": {
        "campaign_slug": "liq-cascade-q2",
        "context": {
            "market_scope": ["BTC-PERP", "ETH-PERP", "SOL-PERP"],
            "thesis_class": "liquidation_squeeze_structure",
            "structural_explanation": "Liquidation cascades can overshoot local liquidity and create reversal windows once forced flow is exhausted.",
            "why_now": "Harvest-prone liquidation clusters and fragmented depth still create aftermath windows that reactive continuation systems misread.",
            "target_regime": ["liquidation_rich", "harvest_active", "crowded_microstructure"],
        },
        "search_definition": {
            "primitive_families": [
                "price_transforms",
                "volume_transforms",
                "derivatives_structure",
                "venue_fragmentation",
                "ecology_state_features",
            ],
            "label_family": "post_liquidation_reversal",
            "horizon_family": "minutes_to_intraday",
            "candidate_family": "liquidation_cascade_exhaustion_family",
            "portfolio_template": "aftermath_reentry_long_short",
            "bounded_search_space": {
                "assets": ["BTC-PERP", "ETH-PERP", "SOL-PERP"],
                "venues": ["binance", "bybit"],
                "holding_windows": ["15m", "30m", "2h"],
            },
        },
        "constraints": {
            "turnover_expectation": "high_but_bounded",
            "cost_assumptions": {"fees_bps": 6, "slippage_model": "stress_depth_aware"},
            "liquidity_assumptions": {"min_depth_usd": 600000, "avoid_thin_hours": True},
            "tradability_story": "Only act after forced-flow exhaustion and never chase the first impulse into obvious stop-hunt zones.",
            "skeptic_constraints": [
                "reject if reversal only exists before cost-aware execution",
                "reject if signal is just naive knife-catching without cross-venue exhaustion confirmation",
            ],
            "rejection_triggers": [
                "signal_is_pre_exhaustion_chasing",
                "oos_signal_sign_flips",
                "paper_live_divergence_is_structural",
            ],
        },
        "modeling": {
            "feature_set": [
                "liquidation_proxy_intensity",
                "depth_gap",
                "sweep_recovery_latency",
                "cross_venue_stress_divergence",
            ],
            "label_spec": "forward_30m_to_2h_after_exhaustion_return",
            "model_family": "tree_boosting",
            "model_config": {"max_depth": 4, "n_estimators": 280},
            "portfolio_logic": "only_after_harvest_exhaustion",
        },
    },
}


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _object_path(spawn_id: str) -> Path:
    return OBJECTS_DIR / f"{spawn_id}.json"


def _history_path(spawn_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{spawn_id}.{status}.json"


def _registry_path(spawn_id: str) -> Path:
    return REGISTRY_DIR / f"{spawn_id}.registry.json"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _slug_from_thesis_id(thesis_id: str) -> str:
    return thesis_id.replace("thesis-", "")


def _next_alpha_index(market: str, thesis_slug: str) -> int:
    if not ALPHA_OBJECTS_DIR.exists():
        return 1
    prefix = f"alpha-{market}-{thesis_slug}-"
    seen: List[int] = []
    pattern = re.compile(r"(\d+)$")
    for path in ALPHA_OBJECTS_DIR.glob("*.json"):
        alpha_id = path.stem
        if not alpha_id.startswith(prefix):
            continue
        match = pattern.search(alpha_id)
        if match:
            seen.append(int(match.group(1)))
    return (max(seen) + 1) if seen else 1


def _template_for(thesis_id: str) -> Dict[str, Any]:
    if thesis_id not in THESIS_TEMPLATE_CATALOG:
        raise KeyError(f"No spawn template is defined for thesis_id {thesis_id}")
    return THESIS_TEMPLATE_CATALOG[thesis_id]


def _alpha_object_from_template(*, thesis_id: str, market: str, spawn_mode: str, source_ref: Dict[str, Any] | None) -> Dict[str, Any]:
    template = _template_for(thesis_id)
    thesis_slug = _slug_from_thesis_id(thesis_id)
    index = _next_alpha_index(market, thesis_slug)
    alpha_id = f"alpha-{market}-{thesis_slug}-{index:03d}"
    context = dict(template["context"])
    context["market"] = market
    context["spawn_mode"] = spawn_mode
    if source_ref:
        context["spawn_source"] = source_ref
    return {
        "alpha_id": alpha_id,
        "thesis_id": thesis_id,
        "campaign_id": f"campaign-{template['campaign_slug']}-{index:03d}",
        "version": 1,
        "status": "thesis_selected",
        "context": context,
        "search_definition": dict(template["search_definition"]),
        "constraints": dict(template["constraints"]),
        "modeling": dict(template["modeling"]),
        "evidence": {
            "evidence_links": [],
            "qualification_summary": {},
            "paper_live_notes": [],
            "falsification_results": {
                "failed_hard_checks": [],
                "soft_failures": [],
                "remaining_watchpoints": [],
            },
        },
        "promotion": {
            "qualification_verdict": None,
            "asset_state": "not_assetized",
            "capital_state": "no_capital_assigned",
            "promotion_notes": [
                f"Spawned from thesis {thesis_id} via {spawn_mode}",
            ],
        },
    }


def _spawn_record(alpha_obj: Dict[str, Any], spawn_mode: str, source_ref: Dict[str, Any] | None) -> Dict[str, Any]:
    return {
        "thesis_spawn_id": f"thesis-spawn-{alpha_obj['alpha_id']}",
        "created_at": _now_iso(),
        "status": "spawned",
        "spawn_mode": spawn_mode,
        "alpha_id": alpha_obj["alpha_id"],
        "thesis_id": alpha_obj["thesis_id"],
        "campaign_id": alpha_obj["campaign_id"],
        "market": alpha_obj["context"]["market"],
        "source_ref": source_ref or {},
        "linked_rulebook_id": "rulebook-v1-crypto" if alpha_obj["context"]["market"] == "crypto" else None,
    }


def _write_spawn_record(record: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    spawn_id = record["thesis_spawn_id"]
    _object_path(spawn_id).write_text(json.dumps(record, indent=2), encoding="utf-8")
    _history_path(spawn_id, record.get("status", "spawned")).write_text(json.dumps(record, indent=2), encoding="utf-8")
    _registry_path(spawn_id).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return _object_path(spawn_id)


def spawn_thesis_track(*, thesis_id: str, market: str, spawn_mode: str = "manual_seed", source_ref: Dict[str, Any] | None = None) -> Dict[str, Any]:
    alpha_obj = _alpha_object_from_template(
        thesis_id=thesis_id,
        market=market,
        spawn_mode=spawn_mode,
        source_ref=source_ref,
    )
    alpha_path = create_alpha_ir(alpha_obj)
    workcell_paths = initialize_workcell(alpha_obj["alpha_id"])
    spawn_record = _spawn_record(alpha_obj, spawn_mode=spawn_mode, source_ref=source_ref)
    spawn_record["alpha_object_path"] = str(alpha_path)
    spawn_record["workcell_paths"] = {key: str(path) for key, path in workcell_paths.items()}
    record_path = _write_spawn_record(spawn_record)
    return {
        "thesis_spawn_path": str(record_path),
        "alpha_object_path": str(alpha_path),
        "alpha_id": alpha_obj["alpha_id"],
        "campaign_id": alpha_obj["campaign_id"],
        "workcell_paths": {key: str(path) for key, path in workcell_paths.items()},
    }


def autospawn_missing_thesis_tracks(*, thesis_population_id: str) -> Dict[str, Any]:
    thesis_population = load_thesis_population(thesis_population_id)
    market = thesis_population["market"]
    spawned: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    bucket_by_thesis = {
        bucket["thesis_id"]: bucket for bucket in thesis_population.get("thesis_buckets", [])
    }
    for thesis_id in thesis_population.get("uninstantiated_theses", []):
        bucket = bucket_by_thesis.get(thesis_id, {})
        autospawn_policy = bucket.get("autospawn_policy")
        effective_priority_band = bucket.get("effective_priority_band") or bucket.get("priority_band")
        if autospawn_policy == "block":
            skipped.append({"thesis_id": thesis_id, "reason": "blocked by thesis priority state"})
            continue
        if autospawn_policy == "manual_only":
            skipped.append({"thesis_id": thesis_id, "reason": "manual-only by thesis priority state"})
            continue
        if autospawn_policy == "throttle":
            skipped.append({"thesis_id": thesis_id, "reason": "throttled by thesis priority state"})
            continue
        if effective_priority_band not in {"high", "medium"}:
            skipped.append({"thesis_id": thesis_id, "reason": "priority too low for auto-spawn"})
            continue
        try:
            spawned.append(
                spawn_thesis_track(
                    thesis_id=thesis_id,
                    market=market,
                    spawn_mode="auto_missing",
                    source_ref={
                        "thesis_population_id": thesis_population_id,
                        "priority_band": effective_priority_band,
                        "ecology_relevance": bucket.get("ecology_relevance"),
                        "autospawn_policy": autospawn_policy or "allow",
                    },
                )
            )
        except KeyError:
            skipped.append({"thesis_id": thesis_id, "reason": "no spawn template defined"})

    return {
        "thesis_population_id": thesis_population_id,
        "market": market,
        "spawned": spawned,
        "skipped": skipped,
        "spawn_count": len(spawned),
    }
