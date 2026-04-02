#!/usr/bin/env python3
"""Acceptance checks for Market V1."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "market" / "runtime" / "v1_acceptance"
OBJECTS_DIR = RUNTIME_DIR / "objects"
HISTORY_DIR = RUNTIME_DIR / "history"
REGISTRY_DIR = RUNTIME_DIR / "registry"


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


def _object_path(acceptance_id: str) -> Path:
    return OBJECTS_DIR / f"{acceptance_id}.json"


def _history_path(acceptance_id: str, status: str) -> Path:
    return HISTORY_DIR / f"{acceptance_id}.{status}.json"


def _registry_path(acceptance_id: str) -> Path:
    return REGISTRY_DIR / f"{acceptance_id}.registry.json"


def _latest_matching_json(objects_dir: Path, *, prefix: str | None = None, contains: str | None = None) -> Dict[str, Any] | None:
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        name = path.stem
        if prefix and not name.startswith(prefix):
            continue
        if contains and contains not in name:
            continue
        payload = _read_json(path)
        payload["_path"] = str(path)
        matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def _check(name: str, passed: bool, detail: str, refs: List[str] | None = None) -> Dict[str, Any]:
    return {
        "name": name,
        "passed": passed,
        "detail": detail,
        "refs": refs or [],
    }


def run_v1_acceptance() -> Path:
    ensure_runtime_layout()

    checks: List[Dict[str, Any]] = []

    qual = _read_json(ROOT / "market" / "runtime" / "qualification_verdict" / "objects" / "qual-verdict-alpha-crypto-liquidity-vacuum-001.json")
    cap = _read_json(ROOT / "market" / "runtime" / "capital_decision" / "objects" / "capital-decision-alpha-crypto-liquidity-vacuum-001.json")
    checks.append(
        _check(
            "canonical_chain_reaches_outer_loop",
            qual.get("status") == "promote_to_assetization_ready" and cap.get("status") == "paper_slot_allocated",
            "Canonical liquidity-vacuum line reaches verdict plus paper allocation.",
            refs=[qual["_path"] if "_path" in qual else str(ROOT / "market" / "runtime" / "qualification_verdict" / "objects" / "qual-verdict-alpha-crypto-liquidity-vacuum-001.json"),
                  str(ROOT / "market" / "runtime" / "capital_decision" / "objects" / "capital-decision-alpha-crypto-liquidity-vacuum-001.json")],
        )
    )

    reasoning = _latest_matching_json(
        ROOT / "market" / "runtime" / "council_reasoning_response" / "objects",
        prefix="council-reasoning-response-alpha-crypto-liquidity-vacuum-001",
    )
    checks.append(
        _check(
            "external_reasoning_sidecar_live",
            bool(reasoning and reasoning.get("council_reasoning_digest", {}).get("headline")),
            "Responses sidecar has a recovered reasoning response for the liquidity-vacuum line.",
            refs=[reasoning["_path"]] if reasoning else [],
        )
    )

    priority_state = _latest_matching_json(
        ROOT / "market" / "runtime" / "thesis_priority_state" / "objects",
        prefix="thesis-priority-state-crypto-",
    )
    funding_entry = None
    if priority_state:
        for entry in priority_state.get("entries", []):
            if entry.get("thesis_id") == "thesis-funding-basis-mean-reversion":
                funding_entry = entry
                break
    checks.append(
        _check(
            "thesis_priority_writeback_active",
            bool(
                funding_entry
                and funding_entry.get("effective_priority_band") in {"high", "medium", "low", "paused"}
                and funding_entry.get("autospawn_policy") in {"allow", "throttle", "manual_only", "block"}
                and isinstance(funding_entry.get("compute_budget_units"), int)
            ),
            "Funding/basis thesis has an applied priority state and is no longer using raw portfolio priority only.",
            refs=[priority_state["_path"]] if priority_state else [],
        )
    )

    population = _latest_matching_json(
        ROOT / "market" / "runtime" / "thesis_population" / "objects",
        prefix="thesis-population-crypto-",
    )
    funding_bucket = None
    if population:
        for bucket in population.get("thesis_buckets", []):
            if bucket.get("thesis_id") == "thesis-funding-basis-mean-reversion":
                funding_bucket = bucket
                break
    checks.append(
        _check(
            "thesis_population_reads_priority_state",
            bool(
                funding_bucket
                and funding_bucket.get("priority_state_applied") is True
                and funding_bucket.get("effective_priority_band") == funding_bucket.get("priority_band")
                and funding_bucket.get("autospawn_policy") in {"allow", "throttle", "manual_only", "block"}
                and (
                    funding_bucket.get("linked_thesis_priority_state_id")
                    or (population or {}).get("linked_thesis_priority_state_id")
                )
            ),
            "Population view reflects thesis-priority writeback rather than portfolio priority alone.",
            refs=[population["_path"]] if population else [],
        )
    )

    autoloop = _latest_matching_json(
        ROOT / "market" / "runtime" / "alpha_autoloop" / "objects",
        prefix="alpha-autoloop-alpha-",
    )
    loop_policy = ((autoloop or {}).get("inner_loop", {}) or {}).get("loop_policy")
    if not loop_policy:
        loop_policy = (autoloop or {}).get("loop_policy", {})
    thesis_policy = (loop_policy or {}).get("thesis_priority_state", {})
    checks.append(
        _check(
            "autoloop_pacing_respects_thesis_priority",
            bool(thesis_policy.get("force_human_review") and thesis_policy.get("max_cycles_per_run") == 1),
            "Autoloop pacing can be throttled into one-cycle pace plus forced human checkpoint.",
            refs=[autoloop["_path"]] if autoloop else [],
        )
    )

    checkpoint = _latest_matching_json(
        ROOT / "market" / "runtime" / "human_review_checkpoint" / "objects",
        prefix="human-review-exp-batch-",
    )
    checks.append(
        _check(
            "human_checkpoint_strictness_is_priority_aware",
            bool(
                checkpoint
                and checkpoint.get("strictness_profile", {}).get("level") == "strict"
                and checkpoint.get("strictness_profile", {}).get("autospawn_policy") == "throttle"
            ),
            "Human checkpoint strictness now incorporates thesis-level pacing posture.",
            refs=[checkpoint["_path"]] if checkpoint else [],
        )
    )

    orchestrator_auto = _latest_matching_json(
        ROOT / "market" / "runtime" / "v1_orchestrator" / "objects",
        prefix="market-v1-orchestrator-alpha-",
    )
    checks.append(
        _check(
            "v1_orchestrator_autoloop_path",
            bool(
                orchestrator_auto
                and orchestrator_auto.get("inner_loop", {}).get("mode") == "autoloop"
                and orchestrator_auto.get("outputs", {}).get("thesis_attention_dispatch_path")
            ),
            "Top-level orchestrator can drive an active alpha through autoloop and refresh market triage in one run.",
            refs=[orchestrator_auto["_path"]] if orchestrator_auto else [],
        )
    )

    orchestrator_bootstrap_error = _latest_matching_json(
        ROOT / "market" / "runtime" / "v1_orchestrator" / "objects",
        prefix="market-v1-orchestrator-alpha-crypto-funding-basis-mean-reversion-003-",
    )
    checks.append(
        _check(
            "v1_orchestrator_bootstrap_failure_is_recorded",
            bool(
                orchestrator_bootstrap_error
                and orchestrator_bootstrap_error.get("status") == "completed_with_inner_loop_error"
                and orchestrator_bootstrap_error.get("inner_loop", {}).get("error", {}).get("type") == "RulebookValidationError"
            ),
            "Top-level orchestrator records bootstrap/rulebook incompatibility instead of crashing the full run.",
            refs=[orchestrator_bootstrap_error["_path"]] if orchestrator_bootstrap_error else [],
        )
    )

    runbook = ROOT / "docs" / "market-v1-runbook.md"
    orchestrator_doc = ROOT / "docs" / "market-v1-orchestrator.md"
    checks.append(
        _check(
            "v1_runbook_exists",
            runbook.exists() and orchestrator_doc.exists(),
            "V1 now has an explicit operating runbook and orchestrator doc.",
            refs=[str(runbook), str(orchestrator_doc)],
        )
    )

    passed_count = sum(1 for item in checks if item["passed"])
    failed = [item["name"] for item in checks if not item["passed"]]
    acceptance_id = f"market-v1-acceptance-{_now_tag()}"
    payload = {
        "market_v1_acceptance_id": acceptance_id,
        "created_at": _now_iso(),
        "status": "passed" if not failed else "failed",
        "summary": {
            "check_count": len(checks),
            "passed_count": passed_count,
            "failed_count": len(failed),
            "failed_checks": failed,
        },
        "checks": checks,
        "definition_of_done": [
            "Top-level orchestrator exists and works for both active and bootstrap lines.",
            "Thesis-priority state affects spawn pace, loop pace, checkpoint strictness, and search expansion.",
            "Canonical chain still reaches verdict, assetization, and paper allocation.",
            "Runbook and architecture docs exist for V1 operation.",
        ],
    }
    _write_json(_object_path(acceptance_id), payload)
    _write_json(_history_path(acceptance_id, payload["status"]), payload)
    _write_json(
        _registry_path(acceptance_id),
        {
            "market_v1_acceptance_id": acceptance_id,
            "status": payload["status"],
            "check_count": len(checks),
            "passed_count": passed_count,
            "created_at": payload["created_at"],
        },
    )
    return _object_path(acceptance_id)
