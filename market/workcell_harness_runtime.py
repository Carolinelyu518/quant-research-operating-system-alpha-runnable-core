#!/usr/bin/env python3
"""Per-alpha workcell harness artifacts for long-running inner-loop work."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from market.alpha_ir_runtime import load_alpha_ir
from market.rulebook_runtime import load_active_rulebook


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime"
WORKCELL_DIR = RUNTIME_DIR / "workcell"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _workcell_base(alpha_id: str) -> Path:
    return WORKCELL_DIR / alpha_id


def _history_dir(alpha_id: str) -> Path:
    return _workcell_base(alpha_id) / "history"


def _progress_path(alpha_id: str) -> Path:
    return _workcell_base(alpha_id) / "workcell_progress.json"


def _campaign_checklist_path(alpha_id: str) -> Path:
    return _workcell_base(alpha_id) / "campaign_checklist.json"


def _verification_checklist_path(alpha_id: str) -> Path:
    return _workcell_base(alpha_id) / "verification_checklist.json"


def _session_handoff_path(alpha_id: str) -> Path:
    return _workcell_base(alpha_id) / "session_handoff.json"


def _ensure_layout(alpha_id: str) -> None:
    _workcell_base(alpha_id).mkdir(parents=True, exist_ok=True)
    _history_dir(alpha_id).mkdir(parents=True, exist_ok=True)


def _latest_object_ref(runtime_name: str, alpha_id: str) -> str | None:
    objects_dir = RUNTIME_DIR / runtime_name / "objects"
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id or payload.get("source_alpha_id") == alpha_id:
            matches.append(
                {
                    "id": path.stem,
                    "created_at": payload.get("created_at", ""),
                }
            )
    if not matches:
        return None
    matches = sorted(matches, key=lambda item: item["created_at"], reverse=True)
    return matches[0]["id"]


def _latest_patch_ids(alpha_id: str, accepted_only: bool = False) -> List[str]:
    objects_dir = RUNTIME_DIR / "patch_proposal" / "objects"
    if not objects_dir.exists():
        return []
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") != alpha_id:
            continue
        if accepted_only and payload.get("status") not in {"accepted_for_trial", "accepted_for_shared_memory"}:
            continue
        matches.append(payload)
    matches = sorted(matches, key=lambda item: item.get("reviewed_at", item.get("created_at", "")), reverse=True)
    return [item["patch_proposal_id"] for item in matches]


def _latest_learning_ids(alpha_id: str) -> List[str]:
    objects_dir = RUNTIME_DIR / "learning_record" / "objects"
    if not objects_dir.exists():
        return []
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") == alpha_id:
            matches.append(payload)
    matches = sorted(matches, key=lambda item: item.get("created_at", ""), reverse=True)
    return [item["learning_record_id"] for item in matches]


def _current_object_refs(alpha_id: str) -> Dict[str, str]:
    refs = {
        "rulebook_id": load_active_rulebook().get("rulebook_id"),
        "alpha_id": alpha_id,
    }
    for runtime_name, key in [
        ("council_round", "council_round_id"),
        ("thesis_portfolio", "thesis_portfolio_id"),
        ("council_scorecard", "council_scorecard_id"),
        ("experiment_batch", "experiment_batch_id"),
        ("qualification_packet", "qualification_packet_id"),
        ("qualification_verdict", "qualification_verdict_id"),
        ("retro_packet", "retro_packet_id"),
        ("selection_round", "selection_round_id"),
        ("operator_scorecard", "operator_scorecard_id"),
        ("alpha_asset", "alpha_asset_id"),
        ("capital_decision", "capital_decision_id"),
    ]:
        latest = _latest_object_ref(runtime_name, alpha_id)
        if latest:
            refs[key] = latest
    accepted_patches = _latest_patch_ids(alpha_id, accepted_only=True)
    if accepted_patches:
        refs["accepted_patch_ids"] = accepted_patches
    learning_ids = _latest_learning_ids(alpha_id)
    if learning_ids:
        refs["learning_record_ids"] = learning_ids
    return refs


def _next_recommended_action(alpha_obj: Dict[str, Any], refs: Dict[str, Any]) -> str:
    if "operator_scorecard_id" in refs and "selection_round_id" in refs:
        return "Use accepted ecology guardrails and operator weights to prepare the next generation search program before compiling another experiment batch."
    if "selection_round_id" in refs:
        return "Translate current survivor and rejection signals into operator weights before widening the next search round."
    if "qualification_verdict_id" in refs:
        return "Emit retro and bounded patches so the next round reflects the latest truth-loop lessons."
    if "experiment_batch_id" in refs:
        return "Import cloud results and emit a qualification packet before making further search changes."
    return "Run bounded council/refinement work until the next experiment batch is ready."


def _falsification_payload(alpha_obj: Dict[str, Any]) -> Dict[str, Any]:
    raw = alpha_obj.get("evidence", {}).get("falsification_results", {})
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return {
            "soft_failures": [],
            "remaining_watchpoints": [str(item) for item in raw],
        }
    return {"soft_failures": [], "remaining_watchpoints": []}


def _current_risks(alpha_obj: Dict[str, Any]) -> List[str]:
    risks: List[str] = []
    falsification = _falsification_payload(alpha_obj)
    risks.extend(falsification.get("soft_failures", []))
    risks.extend(falsification.get("remaining_watchpoints", []))
    risks.extend(alpha_obj.get("constraints", {}).get("skeptic_constraints", [])[:2])
    seen = set()
    ordered: List[str] = []
    for item in risks:
        if not item or item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered[:8]


def _build_campaign_checklist(alpha_obj: Dict[str, Any], refs: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "alpha_id": alpha_obj["alpha_id"],
        "campaign_id": alpha_obj.get("campaign_id"),
        "updated_at": _now_iso(),
        "campaign_status": alpha_obj.get("status"),
        "tasks": [
            {
                "task_id": "council_thesis_round",
                "status": "done" if "council_round_id" in refs else "pending",
                "reason": "formal framing-aware thesis round should exist before search expands",
            },
            {
                "task_id": "compile_experiment_batch",
                "status": "done" if "experiment_batch_id" in refs else "pending",
                "reason": "search ideas must be compiled into a bounded compute object",
            },
            {
                "task_id": "qualification_truth_pass",
                "status": "done" if "qualification_verdict_id" in refs else "pending",
                "reason": "truth-loop verdict is required before promotion or learning",
            },
            {
                "task_id": "selection_round",
                "status": "done" if "selection_round_id" in refs else "pending",
                "reason": "search kernel should compare descendants under common truth pressure",
            },
            {
                "task_id": "operator_reweighting",
                "status": "done" if "operator_scorecard_id" in refs else "pending",
                "reason": "survivor-producing search operators should gain more budget",
            },
            {
                "task_id": "patch_adoption",
                "status": "done" if refs.get("accepted_patch_ids") else "pending",
                "reason": "bounded learning should be trial-adopted after truth review",
            },
            {
                "task_id": "next_generation_search",
                "status": "pending",
                "reason": "prepare generation-2 search using accepted ecology guardrails and operator weights",
            },
        ],
    }


def _build_verification_checklist(alpha_obj: Dict[str, Any], refs: Dict[str, Any]) -> Dict[str, Any]:
    evidence = alpha_obj.get("evidence", {}).get("qualification_summary", {})
    falsification = _falsification_payload(alpha_obj)
    return {
        "alpha_id": alpha_obj["alpha_id"],
        "updated_at": _now_iso(),
        "checks": [
            {
                "check_id": "rulebook_bound",
                "status": "done",
                "detail": "canonical alpha object is already bound to an active rulebook",
            },
            {
                "check_id": "offline_research_available",
                "status": "done" if evidence.get("offline_research") else "pending",
                "detail": "offline research evidence should exist before verdict emission",
            },
            {
                "check_id": "oos_available",
                "status": "done" if evidence.get("out_of_sample") else "pending",
                "detail": "out-of-sample evidence should be present",
            },
            {
                "check_id": "cost_realism_survives",
                "status": "done" if evidence.get("execution", {}).get("cost_adjusted_alpha") else "pending",
                "detail": "cost realism should survive before promotion",
            },
            {
                "check_id": "state_modeling_present",
                "status": "done" if "experiment_batch_id" in refs else "pending",
                "detail": "ecology-aware state modeling should be active in experiment batches",
            },
        ],
        "watchpoints": falsification.get("remaining_watchpoints", []),
        "no_trade_zones": [
            "obvious harvest zone unless thesis explicitly targets aftermath recovery",
            "overly concentrated reactive execution bands without a clear structural edge",
        ],
    }


def _build_progress(alpha_obj: Dict[str, Any], refs: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "alpha_id": alpha_obj["alpha_id"],
        "campaign_id": alpha_obj.get("campaign_id"),
        "updated_at": _now_iso(),
        "workcell_state": "active",
        "alpha_status": alpha_obj.get("status"),
        "current_object_refs": refs,
        "current_risks": _current_risks(alpha_obj),
        "current_objective": "prepare the next bounded inner-loop increment without widening scope",
        "next_recommended_action": _next_recommended_action(alpha_obj, refs),
        "session_count": 1,
        "last_session_note": "Initialized workcell artifacts from canonical runtime objects.",
    }


def _build_handoff(alpha_obj: Dict[str, Any], refs: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "handoff_id": f"handoff-{alpha_obj['alpha_id']}-{_now_tag()}",
        "alpha_id": alpha_obj["alpha_id"],
        "created_at": _now_iso(),
        "bounded_objective": "prepare the next generation search step from current truth and accepted patches",
        "touched_object_refs": refs,
        "touched_files": [],
        "next_recommended_action": _next_recommended_action(alpha_obj, refs),
        "warnings": _current_risks(alpha_obj),
        "note": "This handoff was initialized from current canonical state and should be treated as a bounded relay note, not a new source of truth.",
    }


def initialize_workcell(alpha_id: str) -> Dict[str, Path]:
    _ensure_layout(alpha_id)
    alpha_obj = load_alpha_ir(alpha_id)
    refs = _current_object_refs(alpha_id)

    progress = _build_progress(alpha_obj, refs)
    campaign_checklist = _build_campaign_checklist(alpha_obj, refs)
    verification_checklist = _build_verification_checklist(alpha_obj, refs)
    session_handoff = _build_handoff(alpha_obj, refs)

    _write_json(_progress_path(alpha_id), progress)
    _write_json(_campaign_checklist_path(alpha_id), campaign_checklist)
    _write_json(_verification_checklist_path(alpha_id), verification_checklist)
    _write_json(_session_handoff_path(alpha_id), session_handoff)
    _write_json(_history_dir(alpha_id) / f"{session_handoff['handoff_id']}.json", session_handoff)

    return {
        "workcell_progress": _progress_path(alpha_id),
        "campaign_checklist": _campaign_checklist_path(alpha_id),
        "verification_checklist": _verification_checklist_path(alpha_id),
        "session_handoff": _session_handoff_path(alpha_id),
    }


def record_workcell_session(
    alpha_id: str,
    *,
    objective: str,
    note: str,
    next_action: str,
    warnings: List[str] | None = None,
    touched_object_refs: List[str] | None = None,
    touched_files: List[str] | None = None,
) -> Dict[str, Path]:
    _ensure_layout(alpha_id)
    alpha_obj = load_alpha_ir(alpha_id)
    refs = _current_object_refs(alpha_id)
    progress_path = _progress_path(alpha_id)

    progress = _read_json(progress_path) if progress_path.exists() else _build_progress(alpha_obj, refs)
    progress["updated_at"] = _now_iso()
    progress["session_count"] = int(progress.get("session_count", 0)) + 1
    progress["current_objective"] = objective
    progress["last_session_note"] = note
    progress["next_recommended_action"] = next_action
    progress["current_object_refs"] = refs
    progress["current_risks"] = warnings or _current_risks(alpha_obj)
    _write_json(progress_path, progress)

    handoff = {
        "handoff_id": f"handoff-{alpha_id}-{_now_tag()}",
        "alpha_id": alpha_id,
        "created_at": _now_iso(),
        "bounded_objective": objective,
        "touched_object_refs": {**refs, "session_touched": touched_object_refs or []},
        "touched_files": touched_files or [],
        "next_recommended_action": next_action,
        "warnings": warnings or _current_risks(alpha_obj),
        "note": note,
    }
    _write_json(_session_handoff_path(alpha_id), handoff)
    _write_json(_history_dir(alpha_id) / f"{handoff['handoff_id']}.json", handoff)

    return {
        "workcell_progress": progress_path,
        "session_handoff": _session_handoff_path(alpha_id),
    }
