#!/usr/bin/env python3
"""Top-level V1 orchestrator for the market research spine."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict

from market.alpha_ir_runtime import load_alpha_ir
from market.alpha_lineage_runtime import create_alpha_lineage
from market.alpha_autoloop_runtime import run_alpha_autoloop
from market.context_digest_runtime import write_context_digest
from market.spawned_track_bootstrap_runtime import bootstrap_spawned_track
from market.thesis_attention_dispatch_runtime import dispatch_thesis_attention
from market.thesis_attention_runtime import create_thesis_attention
from market.thesis_population_runtime import create_thesis_population
from market.workcell_harness_runtime import record_workcell_session


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "v1_orchestrator"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
SELECTION_OBJECTS_DIR = ROOT / "market" / "runtime" / "selection_round" / "objects"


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


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(run_id: str) -> Path:
    return OBJECTS_DIR / f"{run_id}.json"


def _history_path(run_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{run_id}.{status}.json"


def _registry_path(run_id: str) -> Path:
    return REGISTRY_DIR / f"{run_id}.registry.json"


def _has_selection_round(alpha_id: str) -> bool:
    if not SELECTION_OBJECTS_DIR.exists():
        return False
    for path in SELECTION_OBJECTS_DIR.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            return True
    return False


def _normalize_market(market: str | None) -> str:
    if not market:
        raise ValueError("market could not be determined for orchestrator run")
    return market


def _run_inner_loop(
    *,
    alpha_id: str,
    mode: str,
    reasoning_backend: str,
    responses_model: str,
    autoloop_cycles: int,
    require_human_approval: bool,
) -> Dict[str, Any]:
    has_selection = _has_selection_round(alpha_id)
    effective_mode = mode
    if mode == "auto":
        effective_mode = "autoloop" if has_selection else "bootstrap"

    try:
        if effective_mode == "bootstrap":
            result = bootstrap_spawned_track(
                alpha_id=alpha_id,
                reasoning_backend=reasoning_backend,
                responses_model=responses_model,
            )
            return {
                "mode": effective_mode,
                "status": result.get("status", "completed"),
                "result": result,
            }

        autoloop_path = run_alpha_autoloop(
            alpha_id,
            cycles=autoloop_cycles,
            require_human_approval=require_human_approval,
        )
        return {
            "mode": effective_mode,
            "status": _read_json(autoloop_path).get("status"),
            "result_path": str(autoloop_path),
            "result": _read_json(autoloop_path),
        }
    except Exception as exc:  # top-level entrypoint should record bounded failures, not crash the whole run
        return {
            "mode": effective_mode,
            "status": "failed",
            "error": {
                "type": exc.__class__.__name__,
                "message": str(exc),
            },
        }


def run_v1_orchestrator(
    *,
    alpha_id: str,
    mode: str = "auto",
    reasoning_backend: str = "auto",
    responses_model: str = "gpt-5",
    autoloop_cycles: int = 1,
    require_human_approval: bool = False,
) -> Path:
    ensure_runtime_layout()
    alpha = load_alpha_ir(alpha_id)
    market = _normalize_market(alpha.get("context", {}).get("market"))

    inner_loop = _run_inner_loop(
        alpha_id=alpha_id,
        mode=mode,
        reasoning_backend=reasoning_backend,
        responses_model=responses_model,
        autoloop_cycles=autoloop_cycles,
        require_human_approval=require_human_approval,
    )

    lineage_path = None
    if _has_selection_round(alpha_id):
        lineage_path = create_alpha_lineage(alpha_id=alpha_id)

    thesis_population_path = create_thesis_population(market=market)
    thesis_attention_path = create_thesis_attention(
        market=market,
        thesis_population_id=Path(thesis_population_path).stem,
    )
    thesis_dispatch_path = dispatch_thesis_attention(Path(thesis_attention_path).stem)
    context_digest_path = write_context_digest(alpha_id)

    run_id = f"market-v1-orchestrator-{alpha_id}-{_now_tag()}"
    record = {
        "market_v1_orchestrator_id": run_id,
        "created_at": _now_iso(),
        "status": "completed" if inner_loop.get("status") != "failed" else "completed_with_inner_loop_error",
        "alpha_id": alpha_id,
        "market": market,
        "serial_order": [
            "inner_loop",
            "alpha_lineage",
            "thesis_population",
            "thesis_attention",
            "thesis_attention_dispatch",
            "context_digest",
        ],
        "inner_loop": inner_loop,
        "outputs": {
            "alpha_lineage_path": str(lineage_path) if lineage_path else None,
            "thesis_population_path": str(thesis_population_path),
            "thesis_attention_path": str(thesis_attention_path),
            "thesis_attention_dispatch_path": str(thesis_dispatch_path),
            "context_digest_path": str(context_digest_path),
        },
        "notes": [
            "This orchestrator keeps the same-alpha hot path serial and then refreshes market-level triage.",
            "Bootstrap and autoloop are unified under one alpha-level entrypoint; market triage is always refreshed afterward.",
        ],
    }

    _write_json(_object_path(run_id), record)
    _write_json(_history_path(run_id, record["status"]), record)
    _write_json(
        _registry_path(run_id),
        {
            "market_v1_orchestrator_id": run_id,
            "alpha_id": alpha_id,
            "market": market,
            "inner_loop_mode": inner_loop["mode"],
            "inner_loop_status": inner_loop["status"],
            "lineage_refreshed": bool(lineage_path),
            "created_at": record["created_at"],
        },
    )

    record_workcell_session(
        alpha_id,
        objective="run the V1 orchestrator over inner loop plus market triage refresh",
        note=f"V1 orchestrator completed in {inner_loop['mode']} mode and refreshed lineage/population/attention/dispatch serially.",
        next_action="If a human checkpoint is pending, review it before asking the same alpha line to spend another descendant cycle.",
        touched_object_refs=[
            Path(thesis_population_path).stem,
            Path(thesis_attention_path).stem,
            Path(thesis_dispatch_path).stem,
        ]
        + ([Path(lineage_path).stem] if lineage_path else []),
        touched_files=[str(_object_path(run_id)), str(context_digest_path)],
    )
    return _object_path(run_id)
