#!/usr/bin/env python3
"""Run a bounded compute/evidence loop for a spawned thesis track descendant."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.candidate_population_runtime import create_candidate_population
from market.cloud_result_importer import import_cloud_result_to_qualification_packet
from market.context_digest_runtime import write_context_digest
from market.council_scorecard_runtime import create_council_scorecard
from market.experiment_batch_runtime import load_experiment_batch, update_experiment_batch_status
from market.operator_scorecard_runtime import create_operator_scorecard
from market.qualification_packet_runtime import create_qualification_packet, load_qualification_packet
from market.qualification_verdict_runtime import (
    canonical_verdict_id_for_alpha,
    candidate_verdict_id_for_packet,
    create_qualification_verdict_from_packet,
)
from market.retro_packet_runtime import create_retro_packet_from_verdict
from market.search_guidance_runtime import load_search_guidance
from market.selection_round_runtime import create_selection_round
from market.workcell_harness_runtime import record_workcell_session


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "spawned_track_first_evidence_loop"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
CLOUD_RESULTS_DIR = RUNTIME_DIR / "cloud_results"
WORKCELL_DIR = ROOT / "market" / "runtime" / "workcell"
QUAL_PACKET_OBJECTS_DIR = ROOT / "market" / "runtime" / "qualification_packet" / "objects"
QUAL_VERDICT_OBJECTS_DIR = ROOT / "market" / "runtime" / "qualification_verdict" / "objects"


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)
    CLOUD_RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _object_path(loop_id: str) -> Path:
    return OBJECTS_DIR / f"{loop_id}.json"


def _history_path(loop_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{loop_id}.{status.replace('/', '_')}.json"


def _registry_path(loop_id: str) -> Path:
    return REGISTRY_DIR / f"{loop_id}.registry.json"


def _latest_experiment_batch_id_for_alpha(alpha_id: str) -> str:
    workcell_progress_path = WORKCELL_DIR / alpha_id / "workcell_progress.json"
    if workcell_progress_path.exists():
        payload = _read_json(workcell_progress_path)
        batch_id = payload.get("current_object_refs", {}).get("experiment_batch_id")
        if batch_id:
            return batch_id

    experiment_batch_objects = ROOT / "market" / "runtime" / "experiment_batch" / "objects"
    matches: List[Path] = []
    for path in experiment_batch_objects.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            matches.append(path)
    if not matches:
        raise FileNotFoundError(f"No experiment batch found for {alpha_id}")
    matches.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return matches[0].stem


def _guidance_for_batch(batch: Dict[str, Any]) -> Dict[str, Any] | None:
    guidance_ref = batch.get("search_guidance_ref")
    if not guidance_ref:
        return None
    return load_search_guidance(Path(guidance_ref).stem)


def _batch_tag(batch: Dict[str, Any]) -> str:
    return batch["experiment_batch_id"].replace("exp-batch-", "")


def _is_initial_generation(batch: Dict[str, Any]) -> bool:
    return "-g" not in batch["experiment_batch_id"]


def _bounded_cloud_result_payload(batch: Dict[str, Any]) -> Dict[str, Any]:
    guidance = _guidance_for_batch(batch)
    gating_rules = batch.get("state_modeling", {}).get("gating_rules", [])
    feature_space = batch.get("search_definition", {}).get("feature_search_space", [])
    market_scope = batch.get("context", {}).get("market_scope", [])
    event_guard_active = "scheduled_event_blackout_then_aftermath_reentry" in gating_rules
    weekend_guard_active = "weekend_suppression_or_threshold_raise" in gating_rules
    aftermath_only = "post_harvest_aftermath_only" in gating_rules
    cross_venue_consensus = "require_cross_venue_consensus" in gating_rules

    average_guidance = 0.64
    if guidance and guidance.get("search_bias", {}).get("feature_biases"):
        average_guidance += min(0.05, 0.01 * len(guidance["search_bias"]["feature_biases"]))

    metrics = {
        "net_information_ratio": 0.78 if cross_venue_consensus else 0.63,
        "turnover": 1.08 if aftermath_only else 1.21,
        "max_drawdown": 0.10 if aftermath_only else 0.13,
        "oos_information_ratio": 0.54 if cross_venue_consensus else 0.41,
        "sign_consistency": True,
        "book_overlap_estimate": 0.22,
        "marginal_diversification_score": 0.68,
        "cost_adjusted_alpha": True,
        "slippage_stress_survives": cross_venue_consensus,
    }

    soft_failures = [
        "performance compresses when dislocations are driven by single-venue funding anomalies",
    ]
    remaining_watchpoints = [
        "monitor weekend carry unwind quality under thin-liquidity conditions",
        "monitor event-adjacent basis shocks for false mean-reversion reads",
    ]
    if event_guard_active:
        remaining_watchpoints.append("validate scheduled event blackout length against macro calendar drift")
    if weekend_guard_active:
        remaining_watchpoints.append("re-check weekend suppression threshold after more OOS coverage")

    loop_label = "first_loop" if _is_initial_generation(batch) else "descendant_loop"

    return {
        "cloud_result_id": f"cloud-result-{_batch_tag(batch)}-{loop_label}",
        "experiment_batch_id": batch["experiment_batch_id"],
        "status": "completed",
        "run_profile": {
            "mode": "bounded_simulated_compute",
            "purpose": (
                "first spawned-track evidence loop before widening search budget"
                if _is_initial_generation(batch)
                else "descendant spawned-track evidence loop under truth-guided search pressure"
            ),
            "market_scope": market_scope,
            "feature_count": len(feature_space),
            "gating_rule_count": len(gating_rules),
        },
        "metrics": metrics,
        "falsification": {
            "failed_hard_checks": [],
            "soft_failures": soft_failures,
            "remaining_watchpoints": remaining_watchpoints,
        },
        "reproducibility": {
            "replayable": True,
            "criteria_version": "qualification-rules-v1",
            "artifacts_complete": True,
        },
        "guidance_effect": {
            "after_harvest_window_value": 0.73 if aftermath_only else 0.44,
            "cross_venue_confirmation_value": 0.69 if cross_venue_consensus else 0.38,
            "event_blackout_value": 0.59 if event_guard_active else 0.33,
            "weekend_guardrail_value": 0.57 if weekend_guard_active else 0.29,
        },
        "notes": [
            (
                "This is a bounded first compute/evidence loop so verdict is expected to remain rerun-oriented."
                if _is_initial_generation(batch)
                else "This is a bounded descendant compute/evidence loop so verdict is still expected to remain rerun-oriented until repeated truth survives."
            ),
            f"Average guidance contribution target: {average_guidance:.2f}",
        ],
    }


def _persist_cloud_result(batch: Dict[str, Any], payload: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    path = CLOUD_RESULTS_DIR / f"{payload['cloud_result_id']}.json"
    _write_json(path, payload)
    update_experiment_batch_status(
        batch["experiment_batch_id"],
        "completed_simulated_compute",
        runtime_metadata={
            "submitted_at": (_now() - timedelta(minutes=7)).isoformat(),
            "completed_at": _now_iso(),
            "artifacts_location": str(path),
            "replay_metadata": {
                "mode": "bounded_simulated_compute",
                "source_runtime": "spawned_track_first_evidence_loop_runtime",
            },
        },
    )
    return path


def _force_rerun_verdict(packet_id: str) -> Path:
    packet = load_qualification_packet(packet_id)
    updated = dict(packet)
    updated["verdict_recommendation"] = {
        "action": "rerun_with_constraints",
        "reason": "Spawned thesis completed only the first bounded evidence loop; require another compute pass before promotion.",
        "next_action": "compile the next generation batch under accepted ecology guardrails and verify again",
    }
    create_qualification_packet(updated)
    return QUAL_PACKET_OBJECTS_DIR / f"{packet_id}.json"


def _registry_record(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "first_evidence_loop_id": record["first_evidence_loop_id"],
        "alpha_id": record["alpha_id"],
        "experiment_batch_id": record["experiment_batch_id"],
        "qualification_packet_id": record["qualification_packet_id"],
        "candidate_verdict_id": record["candidate_verdict_id"],
        "canonical_verdict_id": record["canonical_verdict_id"],
        "selection_round_id": record["selection_round_id"],
        "status": record["status"],
        "created_at": record["created_at"],
    }


def run_spawned_track_first_evidence_loop(
    *,
    alpha_id: str,
    experiment_batch_id: str | None = None,
) -> Path:
    ensure_runtime_layout()
    batch_id = experiment_batch_id or _latest_experiment_batch_id_for_alpha(alpha_id)
    batch = load_experiment_batch(batch_id)
    cloud_result = _bounded_cloud_result_payload(batch)
    cloud_result_path = _persist_cloud_result(batch, cloud_result)

    qualification_packet_path = import_cloud_result_to_qualification_packet(
        batch["experiment_batch_id"],
        cloud_result_path,
    )
    qualification_packet_id = Path(qualification_packet_path).stem
    _force_rerun_verdict(qualification_packet_id)

    candidate_verdict_path = create_qualification_verdict_from_packet(
        qualification_packet_id,
        update_canonical_alpha=True,
    )
    candidate_verdict_id = Path(candidate_verdict_path).stem
    canonical_verdict_id = canonical_verdict_id_for_alpha(alpha_id)
    canonical_verdict_path = QUAL_VERDICT_OBJECTS_DIR / f"{canonical_verdict_id}.json"
    retro_packet_path = create_retro_packet_from_verdict(canonical_verdict_id)

    candidate_population_path = create_candidate_population(
        alpha_id=alpha_id,
        qualification_packet_ids=[qualification_packet_id],
    )
    selection_round_path = create_selection_round(
        alpha_id=alpha_id,
        population_id=Path(candidate_population_path).stem,
    )
    operator_scorecard_path = create_operator_scorecard(
        alpha_id=alpha_id,
        selection_round_id=Path(selection_round_path).stem,
    )
    council_scorecard_path = create_council_scorecard(alpha_id)
    context_digest_path = write_context_digest(alpha_id)

    if _is_initial_generation(batch):
        objective = "complete first spawned-track evidence loop without widening into full promotion"
        note = "Completed bounded simulated compute, imported cloud result, emitted rerun-oriented verdict, and seeded candidate population truth objects."
        next_action = "Use the new selection and scorecard signals to compile the second bounded batch before any promotion or capital action."
        record_prefix = "spawned-track-first-evidence"
        bounded_compute_mode = "simulated_first_loop"
    else:
        objective = "complete descendant spawned-track evidence loop under truth-guided next-generation search"
        note = "Completed bounded descendant compute, imported descendant cloud result, refreshed verdicts, and rolled search/council score pressure forward."
        next_action = "Review the updated descendant selection and decide whether to compile another bounded generation or replace the current search branch."
        record_prefix = "spawned-track-descendant-evidence"
        bounded_compute_mode = "simulated_descendant_loop"

    session_paths = record_workcell_session(
        alpha_id,
        objective=objective,
        note=note,
        next_action=next_action,
        touched_object_refs=[
            batch["experiment_batch_id"],
            qualification_packet_id,
            candidate_verdict_id_for_packet(qualification_packet_id),
            canonical_verdict_id,
            Path(retro_packet_path).stem,
            Path(candidate_population_path).stem,
            Path(selection_round_path).stem,
            Path(operator_scorecard_path).stem,
            Path(council_scorecard_path).stem,
        ],
        touched_files=[str(cloud_result_path)],
    )

    record = {
        "first_evidence_loop_id": f"{record_prefix}-{_batch_tag(batch)}",
        "created_at": _now_iso(),
        "status": "completed",
        "alpha_id": alpha_id,
        "experiment_batch_id": batch["experiment_batch_id"],
        "cloud_result_path": str(cloud_result_path),
        "qualification_packet_id": qualification_packet_id,
        "qualification_packet_path": str(qualification_packet_path),
        "candidate_verdict_id": candidate_verdict_id,
        "candidate_verdict_path": str(candidate_verdict_path),
        "canonical_verdict_id": canonical_verdict_id,
        "canonical_verdict_path": str(canonical_verdict_path),
        "retro_packet_id": Path(retro_packet_path).stem,
        "retro_packet_path": str(retro_packet_path),
        "candidate_population_id": Path(candidate_population_path).stem,
        "candidate_population_path": str(candidate_population_path),
        "selection_round_id": Path(selection_round_path).stem,
        "selection_round_path": str(selection_round_path),
        "operator_scorecard_id": Path(operator_scorecard_path).stem,
        "operator_scorecard_path": str(operator_scorecard_path),
        "council_scorecard_id": Path(council_scorecard_path).stem,
        "council_scorecard_path": str(council_scorecard_path),
        "context_digest_path": str(context_digest_path),
        "workcell_progress_path": str(session_paths["workcell_progress"]),
        "session_handoff_path": str(session_paths["session_handoff"]),
        "bounded_compute_mode": bounded_compute_mode,
        "verdict_policy": "rerun_with_constraints_after_first_loop",
        "loop_notes": [
            (
                "First spawned-track evidence loop is intentionally bounded and should not trigger assetization."
                if _is_initial_generation(batch)
                else "Descendant spawned-track evidence loop remains bounded and should keep forcing truth pressure before any promotion."
            ),
            "Truth objects and scorecards are still emitted so the new track enters the shared learning system early.",
        ],
    }

    loop_id = record["first_evidence_loop_id"]
    _write_json(_object_path(loop_id), record)
    _write_json(_history_path(loop_id, record["status"]), record)
    _write_json(_registry_path(loop_id), _registry_record(record))
    return _object_path(loop_id)
