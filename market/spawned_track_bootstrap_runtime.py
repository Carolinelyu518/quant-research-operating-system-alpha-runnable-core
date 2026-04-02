#!/usr/bin/env python3
"""Bootstrap a newly spawned thesis track into its first bounded inner-loop step."""

from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir, update_alpha_ir_section
from market.context_digest_runtime import write_context_digest
from market.council_memory_runtime import create_council_memory_packet
from market.local_env_runtime import load_local_env
from market.openai_responses_client import send_and_import_council_reasoning_request
from market.openai_responses_runtime import create_council_reasoning_request
from market.refinement_compiler import compile_and_store_experiment_batch
from market.rulebook_runtime import load_active_rulebook, validate_thesis_scope
from market.search_guidance_runtime import create_search_guidance
from market.workcell_harness_runtime import record_workcell_session
from market.council_runtime import create_council_round, create_thesis_portfolio


ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = ROOT / "market" / "runtime" / "spawned_track_bootstrap"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"
COUNCIL_RUNNER_PATH = ROOT / "market" / "councils" / "run_council.py"
DEFAULT_INPUTS = [
    ROOT / "market" / "contracts" / "market_ecology_packet.example.json",
    ROOT / "market" / "contracts" / "market_structure_packet.example.json",
    ROOT / "market" / "contracts" / "macro_event_packet.example.json",
    ROOT / "market" / "contracts" / "technology_review_packet.example.json",
    ROOT / "market" / "contracts" / "internal_failure_packet.example.json",
]


def ensure_runtime_layout() -> None:
    OBJECTS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_council_runner_module():
    spec = importlib.util.spec_from_file_location("spawned_track_run_council", COUNCIL_RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load council runner from {COUNCIL_RUNNER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _object_path(bootstrap_id: str) -> Path:
    return OBJECTS_DIR / f"{bootstrap_id}.json"


def _history_path(bootstrap_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{bootstrap_id}.{status}.json"


def _registry_path(bootstrap_id: str) -> Path:
    return REGISTRY_DIR / f"{bootstrap_id}.registry.json"


def _load_api_key() -> str | None:
    load_local_env(ROOT)
    env_key = os.getenv("OPENAI_API_KEY")
    if env_key:
        return env_key
    return None


def _active_thesis_council_roles() -> List[str]:
    phase_prompts_path = ROOT / "market" / "councils" / "phase_prompts.json"
    payload = _read_json(phase_prompts_path)
    thesis_phases = payload.get("thesis_formation_council", {})
    ordered: List[str] = []
    seen = set()
    for phase in thesis_phases.values():
        for role_id in phase.get("speaking_order", []):
            if role_id in seen:
                continue
            seen.add(role_id)
            ordered.append(role_id)
    return ordered


def _record_council_objects(alpha_obj: Dict[str, Any], rulebook_id: str) -> Dict[str, str]:
    context = alpha_obj.get("context", {})
    search = alpha_obj.get("search_definition", {})
    constraints = alpha_obj.get("constraints", {})
    council_style = os.getenv("COUNCIL_STYLE", "pluggable_public_release")
    thesis_entry = {
        "thesis_id": alpha_obj.get("thesis_id"),
        "priority_band": "high" if context.get("ecology_priority") == "high" else "normal",
        "ecology_relevance": context.get("ecology_priority", "normal"),
        "why_selected": context.get("why_now"),
    }
    rejected = []
    if any("reactive" in item.lower() or "crowded" in item.lower() for item in constraints.get("skeptic_constraints", [])):
        rejected.append(
            {
                "thesis_id": "thesis-short-horizon-breakout-chasing",
                "reason": "too close to crowded reactive behavior under current ecology framing",
            }
        )
    thesis_portfolio_path = create_thesis_portfolio(
        market=context.get("market", "unknown"),
        theses=[thesis_entry],
        rejected_theses=rejected,
        linked_rulebook_id=rulebook_id,
    )
    council_round_path = create_council_round(
        round_type="thesis_bootstrap",
        alpha_scope=[alpha_obj.get("alpha_id")],
        input_packets=list(context.get("input_packet_refs", {}).values()),
        participating_roles=_active_thesis_council_roles(),
        dominant_frame="public_generalist" if council_style == "public_generalist" else "pluggable_public_release",
        debate_focus=(
            [
                "map concentrated reactive zones",
                "simulate likely structural pressure paths",
                "prefer bounded tactical entry in safer execution zones",
            ]
            if council_style == "public_generalist"
            else [
                "state the active structural mechanism",
                "translate the thesis into a bounded searchable campaign",
                "define explicit falsification pressure before search expands",
            ]
        ),
        outputs=[Path(thesis_portfolio_path).stem, alpha_obj.get("campaign_id"), alpha_obj.get("thesis_id")],
        linked_rulebook_id=rulebook_id,
    )
    return {
        "council_round_path": str(council_round_path),
        "thesis_portfolio_path": str(thesis_portfolio_path),
        "candidate_family": search.get("candidate_family"),
    }


def _write_bootstrap_record(record: Dict[str, Any]) -> Path:
    ensure_runtime_layout()
    bootstrap_id = record["bootstrap_id"]
    _object_path(bootstrap_id).write_text(json.dumps(record, indent=2), encoding="utf-8")
    _history_path(bootstrap_id, record.get("status", "recorded")).write_text(json.dumps(record, indent=2), encoding="utf-8")
    _registry_path(bootstrap_id).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return _object_path(bootstrap_id)


def bootstrap_spawned_track(
    *,
    alpha_id: str,
    reasoning_backend: str = "auto",
    responses_model: str = "gpt-5",
) -> Dict[str, Any]:
    council_module = _load_council_runner_module()
    rulebook = load_active_rulebook()
    alpha_obj = load_alpha_ir(alpha_id)
    validate_thesis_scope(alpha_obj, rulebook)

    input_paths = [str(path) for path in DEFAULT_INPUTS if path.exists()]
    council_packets, inputs_received = council_module.load_council_inputs(input_paths)
    if "council_memory_packet" not in council_packets:
        memory_path = create_council_memory_packet(alpha_id)
        council_packets["council_memory_packet"] = _read_json(memory_path)
        inputs_received.append(str(memory_path))

    council_enrichment = council_module.derive_council_enrichment(alpha_obj, rulebook, council_packets)
    update_alpha_ir_section(
        alpha_id,
        "context",
        {
            "council_last_run": "thesis_bootstrap",
            "rulebook_id": rulebook["rulebook_id"],
            **council_enrichment["context_patch"],
        },
    )
    update_alpha_ir_section(
        alpha_id,
        "search_definition",
        {
            "council_phase_stack": ["plan-ceo-review", "plan-eng-review", "review"],
            **council_enrichment["search_patch"],
        },
    )
    update_alpha_ir_section(
        alpha_id,
        "constraints",
        {
            "council_review_status": "bootstrap_reviewed_under_active_rulebook",
            **council_enrichment["constraint_patch"],
        },
    )
    alpha_obj = load_alpha_ir(alpha_id)

    council_summary = council_module.build_thesis_council_summary(
        alpha_obj=alpha_obj,
        task_definition=_read_json(ROOT / "market" / "councils" / "tasks.json").get("thesis_formation_council", {}),
        phase_prompts=_read_json(ROOT / "market" / "councils" / "phase_prompts.json").get("thesis_formation_council", {}),
        rulebook=rulebook,
        inputs_received=inputs_received,
        council_enrichment=council_enrichment,
    )
    council_object_refs = _record_council_objects(alpha_obj, rulebook["rulebook_id"])
    context_digest_path = write_context_digest(alpha_id)

    api_key = _load_api_key()
    effective_backend = reasoning_backend
    if reasoning_backend == "auto":
        effective_backend = "openai_responses" if api_key else "local"

    reasoning_request_path = None
    reasoning_response_path = None
    search_guidance_path = None
    if effective_backend == "openai_responses":
        reasoning_request_path = create_council_reasoning_request(
            alpha_obj=alpha_obj,
            council_summary=council_summary,
            context_digest=_read_json(context_digest_path),
            council_memory_packet=council_packets["council_memory_packet"],
            model=responses_model,
        )
        if api_key:
            reasoning_response_path = send_and_import_council_reasoning_request(
                Path(reasoning_request_path).stem,
                api_key=api_key,
            )
            search_guidance_path = create_search_guidance(alpha_id)

    experiment_batch_path = compile_and_store_experiment_batch(alpha_id)
    session_paths = record_workcell_session(
        alpha_id,
        objective="complete spawned thesis bootstrap into first bounded council/search handoff",
        note="Bootstrap run completed through council enrichment, optional reasoning sidecar, and first experiment batch compilation.",
        next_action="Run the first compute/evidence loop for this spawned thesis before widening search or promoting budget.",
        touched_object_refs=[
            Path(context_digest_path).stem,
            Path(experiment_batch_path).stem,
        ]
        + ([Path(reasoning_response_path).stem] if reasoning_response_path else []),
        touched_files=[],
    )

    record = {
        "bootstrap_id": f"spawned-track-bootstrap-{alpha_id}",
        "created_at": _now_iso(),
        "status": "completed",
        "alpha_id": alpha_id,
        "reasoning_backend": effective_backend,
        "responses_model": responses_model if effective_backend == "openai_responses" else None,
        "input_paths": inputs_received,
        "council_memory_packet_id": council_packets["council_memory_packet"].get("council_memory_packet_id"),
        "context_digest_path": str(context_digest_path),
        "council_summary_mode": council_summary.get("council_mode"),
        "council_object_refs": council_object_refs,
        "reasoning_request_path": str(reasoning_request_path) if reasoning_request_path else None,
        "reasoning_response_path": str(reasoning_response_path) if reasoning_response_path else None,
        "search_guidance_path": str(search_guidance_path) if search_guidance_path else None,
        "experiment_batch_path": str(experiment_batch_path),
        "workcell_update_paths": {key: str(path) for key, path in session_paths.items()},
        "linked_rulebook_id": rulebook["rulebook_id"],
    }
    record_path = _write_bootstrap_record(record)
    record["bootstrap_record_path"] = str(record_path)
    return record
