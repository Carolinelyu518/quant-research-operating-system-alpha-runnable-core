#!/usr/bin/env python3
"""Build a compact catalog summary across all alpha lines."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from market.alpha_ir_runtime import load_alpha_ir
from market.rulebook_runtime import RulebookValidationError, load_active_rulebook, validate_thesis_scope


ROOT = Path(__file__).resolve().parents[1]
ALPHA_DIR = ROOT / "market" / "runtime" / "alpha_ir" / "objects"
RUNTIME_ROOT = ROOT / "market" / "runtime"
DOCS_DIR = ROOT / "docs"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _latest_runtime_object(runtime_name: str, alpha_id: str) -> Dict[str, Any] | None:
    objects_dir = RUNTIME_ROOT / runtime_name / "objects"
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") != alpha_id and payload.get("source_alpha_id") != alpha_id:
            continue
        payload["_path"] = str(path)
        matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def _list_alpha_ids() -> List[str]:
    if not ALPHA_DIR.exists():
        return []
    return sorted(path.stem for path in ALPHA_DIR.glob("*.json"))


def _safe_candidate_verdict(alpha_id: str) -> Dict[str, Any] | None:
    objects_dir = RUNTIME_ROOT / "qualification_verdict" / "objects"
    if not objects_dir.exists():
        return None
    matches: List[Dict[str, Any]] = []
    for path in objects_dir.glob("*.json"):
        payload = _read_json(path)
        if payload.get("alpha_id") != alpha_id:
            continue
        if payload.get("verdict_scope") != "candidate":
            continue
        payload["_path"] = str(path)
        matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def _classify_alpha(alpha_obj: Dict[str, Any], rulebook: Dict[str, Any]) -> Tuple[str, str]:
    alpha_id = alpha_obj["alpha_id"]
    try:
        validate_thesis_scope(alpha_obj, rulebook)
        rulebook_ok = True
    except RulebookValidationError as exc:
        return "blocked", f"rulebook_incompatible: {exc}"

    autoloop = _latest_runtime_object("alpha_autoloop", alpha_id)
    lineage = _latest_runtime_object("alpha_lineage", alpha_id)
    asset = _latest_runtime_object("alpha_asset", alpha_id)
    capital = _latest_runtime_object("capital_decision", alpha_id)
    verdict = _safe_candidate_verdict(alpha_id) or _latest_runtime_object("qualification_verdict", alpha_id)
    council = _latest_runtime_object("council_scorecard", alpha_id)
    operator = _latest_runtime_object("operator_scorecard", alpha_id)
    retro = _latest_runtime_object("retro_packet", alpha_id)

    promotion = alpha_obj.get("promotion", {})
    qualification_status = promotion.get("qualification_verdict") or (verdict or {}).get("status")

    if asset and capital and qualification_status == "promote_to_assetization_ready":
        return "canonical", "canonical_chain_reaches_outer_loop"

    if autoloop or lineage:
        if (autoloop or {}).get("status") == "awaiting_human_review":
            return "active", "live_descendant_line_waiting_for_human_review"
        return "active", "live_descendant_line_with_search_and_truth_feedback"

    if verdict or council or operator or retro:
        return "watch-only", "truth_objects_exist_but_not_yet_population_native"

    if rulebook_ok:
        return "legacy", "rulebook_compatible_but_not_migrated_into_current_v1_flow"

    return "legacy", "default_legacy_state"


def _recommended_next_action(classification: str, alpha_id: str) -> str:
    autoloop = _latest_runtime_object("alpha_autoloop", alpha_id)
    digest = _latest_runtime_object("context_digest", alpha_id)

    if classification == "active":
        if (autoloop or {}).get("status") == "awaiting_human_review":
            return "review_pending_checkpoint"
        if digest and digest.get("next_action"):
            return "continue_bounded_generation"
        return "continue_active_line"

    if classification == "canonical":
        return "observe_as_reference_line"

    if classification == "watch-only":
        return "read_case_summary_before_reactivation"

    if classification == "legacy":
        return "migrate_later_if_still_interesting"

    if classification == "blocked":
        return "ignore_for_now_or_migrate_rulebook"

    return "inspect_manually"


def _summary_row(alpha_id: str, classification: str, reason: str, alpha_obj: Dict[str, Any]) -> Dict[str, Any]:
    latest_case_summary = DOCS_DIR / f"alpha-case-summary-{alpha_id.removeprefix('alpha-')}.md"
    return {
        "alpha_id": alpha_id,
        "thesis_id": alpha_obj.get("thesis_id"),
        "market": alpha_obj.get("context", {}).get("market"),
        "thesis_class": alpha_obj.get("context", {}).get("thesis_class"),
        "status": alpha_obj.get("status"),
        "classification": classification,
        "reason": reason,
        "recommended_next_action": _recommended_next_action(classification, alpha_id),
        "case_summary_path": str(latest_case_summary) if latest_case_summary.exists() else None,
    }


def build_alpha_catalog() -> Dict[str, Any]:
    rulebook = load_active_rulebook()
    rows: List[Dict[str, Any]] = []
    counts = {"active": 0, "canonical": 0, "legacy": 0, "blocked": 0, "watch-only": 0}
    for alpha_id in _list_alpha_ids():
        alpha_obj = load_alpha_ir(alpha_id)
        classification, reason = _classify_alpha(alpha_obj, rulebook)
        counts[classification] += 1
        rows.append(_summary_row(alpha_id, classification, reason, alpha_obj))
    rows.sort(key=lambda item: (item["classification"], item["alpha_id"]))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "linked_rulebook_id": rulebook.get("rulebook_id"),
        "counts": counts,
        "rows": rows,
    }


def build_alpha_catalog_markdown() -> str:
    catalog = build_alpha_catalog()
    lines = [
        "# Alpha Catalog Summary",
        "",
        f"Generated at: `{catalog['generated_at']}`",
        "",
        f"Linked rulebook: `{catalog['linked_rulebook_id']}`",
        "",
        "## Counts",
        "",
    ]
    for key in ["active", "canonical", "watch-only", "legacy", "blocked"]:
        lines.append(f"- `{key}`: {catalog['counts'].get(key, 0)}")
    lines.extend(
        [
            "",
            "## Alpha Table",
            "",
            "| alpha_id | thesis_id | classification | status | recommended_next_action | reason |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in catalog["rows"]:
        lines.append(
            f"| `{row['alpha_id']}` | `{row['thesis_id']}` | `{row['classification']}` | `{row['status']}` | `{row['recommended_next_action']}` | `{row['reason']}` |"
        )
    lines.extend(
        [
            "",
            "## Classification Meaning",
            "",
            "- `active`: currently in the descendant/autoloop/search-truth loop.",
            "- `canonical`: canonical chain already reaches outer-loop shape.",
            "- `watch-only`: useful truth objects exist, but the line is not yet fully population-native.",
            "- `legacy`: still compatible enough to read, but not part of the current V1 operating path.",
            "- `blocked`: incompatible with the active rulebook and should not be pushed forward without migration.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_alpha_catalog_summary() -> Path:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    path = DOCS_DIR / "alpha-catalog-summary.md"
    path.write_text(build_alpha_catalog_markdown(), encoding="utf-8")
    return path
