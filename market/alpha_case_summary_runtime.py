#!/usr/bin/env python3
"""Build a concise markdown case summary for one alpha line."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = ROOT / "market" / "runtime"
DOCS_DIR = ROOT / "docs"


def _read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _latest_object(runtime_name: str, alpha_id: str) -> Dict[str, Any] | None:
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


def _slug_from_alpha(alpha_id: str) -> str:
    return alpha_id.removeprefix("alpha-")


def _latest_candidate_verdict(alpha_id: str) -> Dict[str, Any] | None:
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


def _alpha_ir_object(alpha_id: str) -> Dict[str, Any] | None:
    path = RUNTIME_ROOT / "alpha_ir" / "objects" / f"{alpha_id}.json"
    if not path.exists():
        return None
    payload = _read_json(path)
    payload["_path"] = str(path)
    return payload


def _bullet_list(items: List[str]) -> str:
    if not items:
        return "- none"
    return "\n".join(f"- {item}" for item in items)


def _top_role_titles(scorecard: Dict[str, Any] | None) -> List[str]:
    if not scorecard:
        return []
    top_ids = set(scorecard.get("top_weighted_roles", []))
    titles: List[str] = []
    for role in scorecard.get("roles", []):
        if role.get("role_id") in top_ids:
            titles.append(role.get("title", role.get("role_id")))
    return titles


def _top_operator_ids(scorecard: Dict[str, Any] | None) -> List[str]:
    if not scorecard:
        return []
    return scorecard.get("top_weighted_operators", [])


def _lineage_latest_candidate(lineage: Dict[str, Any] | None) -> Dict[str, Any] | None:
    if not lineage:
        return None
    candidates = lineage.get("candidate_nodes", [])
    if not candidates:
        return None
    candidates = sorted(candidates, key=lambda item: item.get("generation", 0), reverse=True)
    return candidates[0]


def build_alpha_case_summary(alpha_id: str) -> str:
    digest = _latest_object("context_digest", alpha_id)
    alpha_ir = _alpha_ir_object(alpha_id)
    lineage = _latest_object("alpha_lineage", alpha_id)
    retro = _latest_object("retro_packet", alpha_id)
    operator_scorecard = _latest_object("operator_scorecard", alpha_id)
    council_scorecard = _latest_object("council_scorecard", alpha_id)
    latest_candidate_verdict = _latest_candidate_verdict(alpha_id)
    latest_candidate = _lineage_latest_candidate(lineage)

    if not digest and not alpha_ir:
        raise FileNotFoundError(f"No alpha_ir or context digest found for {alpha_id}")

    if not digest and alpha_ir:
        context = alpha_ir.get("context", {})
        search_definition = alpha_ir.get("search_definition", {})
        digest = {
            "current_thesis": {
                "thesis_id": alpha_ir.get("thesis_id"),
                "market": context.get("market"),
                "thesis_class": context.get("thesis_class"),
                "structural_explanation": context.get("structural_explanation", "No structural explanation recorded yet."),
                "target_regime": context.get("target_regime", []),
            },
            "current_search_posture": {
                "primitive_families": search_definition.get("primitive_families", []),
                "input_signal_axes": search_definition.get("input_signal_axes", []),
            },
            "promotion_snapshot": {
                "qualification_verdict": alpha_ir.get("promotion", {}).get("qualification_verdict"),
            },
            "next_action": "Generate richer runtime evidence before treating this line as a mature case.",
            "_path": alpha_ir.get("_path"),
        }

    thesis = digest.get("current_thesis", {})
    search = digest.get("current_search_posture", {})
    verdict_status = (latest_candidate_verdict or {}).get("status") or digest.get("promotion_snapshot", {}).get("qualification_verdict")
    guidance = (latest_candidate_verdict or {}).get("guidance_contribution_summary", {})
    watchpoints = ((latest_candidate_verdict or {}).get("falsification_summary", {}) or {}).get("watchpoints", [])
    retro_failure = ((retro or {}).get("retrospective", {}) or {}).get("what_failed", [])
    next_action = digest.get("next_action")

    top_roles = _top_role_titles(council_scorecard)
    top_operators = _top_operator_ids(operator_scorecard)

    latest_candidate_id = (latest_candidate or {}).get("candidate_id", "unknown")
    latest_generation = (lineage or {}).get("current_generation", "unknown")
    latest_candidate_status = (latest_candidate or {}).get("status", "unknown")
    mutation_summary = (latest_candidate or {}).get("mutation_summary")

    created_at = datetime.now(timezone.utc).isoformat()
    doc = f"""# Alpha Case Summary: `{alpha_id}`

Generated at: `{created_at}`

## Thesis

- `alpha_id`: `{alpha_id}`
- `thesis_id`: `{thesis.get("thesis_id")}`
- `market`: `{thesis.get("market")}`
- `thesis_class`: `{thesis.get("thesis_class")}`

Structural idea:

{thesis.get("structural_explanation")}

Ecology framing:

{_bullet_list(thesis.get("target_regime", []))}

## Current State

- latest candidate generation: `{latest_generation}`
- latest candidate id: `{latest_candidate_id}`
- latest candidate status: `{latest_candidate_status}`
- latest verdict: `{verdict_status}`
- next action: `{next_action}`

## Current Search Posture

Primitive families:

{_bullet_list(search.get("primitive_families", []))}

Input signal axes:

{_bullet_list(search.get("input_signal_axes", []))}

## What The System Stabilized Around

Top council roles:

{_bullet_list(top_roles)}

Top search operators:

{_bullet_list(top_operators[:8])}

Latest mutation summary:

{mutation_summary or "No mutation summary recorded."}

## Why It Is Still Bounded

Latest guidance contribution:

- guidance present: `{guidance.get("guidance_present")}`
- assessment: `{guidance.get("assessment")}`
- average value: `{guidance.get("average_value")}`

Active watchpoints:

{_bullet_list(watchpoints)}

Retro failure motifs:

{_bullet_list(retro_failure)}

## Practical Judgment

This line currently looks:

- not dead
- not promotion-ready
- still worth bounded continuation only if the next cycle removes real fragility

If the next cycle returns the same verdict and the same watchpoints, it should
be de-prioritized rather than widened.

## Canonical Refs

- context digest: `{digest.get("_path")}`
- lineage: `{(lineage or {}).get("_path")}`
- latest candidate verdict: `{(latest_candidate_verdict or {}).get("_path")}`
- operator scorecard: `{(operator_scorecard or {}).get("_path")}`
- council scorecard: `{(council_scorecard or {}).get("_path")}`
- retro packet: `{(retro or {}).get("_path")}`
"""
    return doc


def write_alpha_case_summary(alpha_id: str) -> Path:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    path = DOCS_DIR / f"alpha-case-summary-{_slug_from_alpha(alpha_id)}.md"
    path.write_text(build_alpha_case_summary(alpha_id), encoding="utf-8")
    return path
