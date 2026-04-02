#!/usr/bin/env python3
"""Sidecar builder for OpenAI Responses council reasoning requests."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = ROOT / "market" / "runtime"
REQUEST_DIR = RUNTIME_DIR / "council_reasoning_request"
RESPONSE_DIR = RUNTIME_DIR / "council_reasoning_response"


def _ensure_layout(base: Path) -> None:
    (base / "objects").mkdir(parents=True, exist_ok=True)
    (base / "history").mkdir(parents=True, exist_ok=True)
    (base / "registry").mkdir(parents=True, exist_ok=True)


def ensure_runtime_layout() -> None:
    _ensure_layout(REQUEST_DIR)
    _ensure_layout(RESPONSE_DIR)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_tag() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")


def _object_path(base: Path, object_id: str) -> Path:
    return base / "objects" / f"{object_id}.json"


def _history_path(base: Path, object_id: str, status: str) -> Path:
    safe_status = str(status).replace("/", "_")
    return base / "history" / f"{object_id}.{safe_status}.json"


def _registry_path(base: Path, object_id: str) -> Path:
    return base / "registry" / f"{object_id}.registry.json"


def _write_sidecar_object(base: Path, object_id: str, status: str, obj: Dict[str, Any]) -> Path:
    _ensure_layout(base)
    object_path = _object_path(base, object_id)
    history_path = _history_path(base, object_id, status)
    registry_path = _registry_path(base, object_id)
    object_path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    history_path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    registry = {
        "object_id": object_id,
        "status": status,
        "created_at": obj.get("created_at"),
        "alpha_id": obj.get("alpha_id"),
        "backend": obj.get("backend"),
        "model": obj.get("model"),
    }
    registry_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return object_path


def _build_instructions() -> str:
    return (
        "You are the external reasoning layer for the Council Kernel. "
        "Reason over the provided bounded context, market-ecology evidence, council memory, "
        "and canonical alpha summary. Do not invent new truth objects. "
        "Do not override rulebook guardrails. "
        "Produce thesis-facing reasoning that strengthens council deliberation, "
        "skeptic constraints, and research priorities."
    )


def _structured_output_schema() -> Dict[str, Any]:
    return {
        "type": "json_schema",
        "name": "council_reasoning_output",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "thesis_refinement_notes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "summary": {"type": "string"},
                            "rationale": {"type": "string"},
                        },
                        "required": ["summary", "rationale"],
                    },
                },
                "new_ecology_links": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "link": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["link", "reason"],
                    },
                },
                "skeptic_reinforcements": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "constraint": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["constraint", "reason"],
                    },
                },
                "research_priority_adjustments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "change": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["change", "reason"],
                    },
                },
            },
            "required": [
                "thesis_refinement_notes",
                "new_ecology_links",
                "skeptic_reinforcements",
                "research_priority_adjustments",
            ],
        },
    }


def _build_input_bundle(
    *,
    alpha_obj: Dict[str, Any],
    council_summary: Dict[str, Any],
    context_digest: Dict[str, Any],
    council_memory_packet: Dict[str, Any],
) -> Dict[str, Any]:
    council_style = os.getenv("COUNCIL_STYLE", "pluggable_public_release")
    return {
        "task": "bounded_council_reasoning",
        "alpha_ref": {
            "alpha_id": alpha_obj.get("alpha_id"),
            "status": alpha_obj.get("status"),
            "version": alpha_obj.get("version"),
            "thesis_id": alpha_obj.get("thesis_id"),
        },
        "current_thesis": context_digest.get("current_thesis", {}),
        "current_search_posture": context_digest.get("current_search_posture", {}),
        "council_view": council_summary.get("council_view", {}),
        "generated_packets": council_summary.get("generated_packets", {}),
        "open_questions": context_digest.get("open_questions", []),
        "active_risks": context_digest.get("active_risks", []),
        "council_memory": {
            "relevant_episodes": council_memory_packet.get("relevant_episodes", []),
            "durable_lessons": council_memory_packet.get("durable_lessons", []),
            "associative_links": council_memory_packet.get("associative_links", []),
            "active_unresolved_questions": council_memory_packet.get("active_unresolved_questions", []),
            "mask_out": council_memory_packet.get("mask_out", []),
        },
        "required_outputs": [
            "thesis_refinement_notes",
            "new_ecology_links",
            "skeptic_reinforcements",
            "research_priority_adjustments",
        ],
        "output_style": f"concise, structured, grounded in retrieved memory and current packets, aligned with council style: {council_style}",
    }


def build_council_reasoning_request(
    *,
    alpha_obj: Dict[str, Any],
    council_summary: Dict[str, Any],
    context_digest: Dict[str, Any],
    council_memory_packet: Dict[str, Any],
    model: str,
    previous_response_id: str | None = None,
    conversation: str | None = None,
) -> Dict[str, Any]:
    alpha_id = alpha_obj.get("alpha_id")
    rulebook_id = (
        alpha_obj.get("rulebook_ref", {}).get("rulebook_id")
        or context_digest.get("linked_rulebook_id")
    )
    request_id = f"council-reasoning-{alpha_id}-{_now_tag()}"
    input_bundle = _build_input_bundle(
        alpha_obj=alpha_obj,
        council_summary=council_summary,
        context_digest=context_digest,
        council_memory_packet=council_memory_packet,
    )
    request_payload: Dict[str, Any] = {
        "model": model,
        "instructions": _build_instructions(),
        "input": json.dumps(input_bundle, indent=2, ensure_ascii=False),
        "text": {
            "format": _structured_output_schema(),
        },
        "metadata": {
            "alpha_id": alpha_id,
            "council": council_summary.get("council"),
            "rulebook_id": rulebook_id,
            "reasoning_scope": "council_kernel_sidecar",
        },
    }
    if previous_response_id:
        request_payload["previous_response_id"] = previous_response_id
    if conversation:
        request_payload["conversation"] = conversation

    return {
        "council_reasoning_request_id": request_id,
        "created_at": _now_iso(),
        "status": "prepared",
        "backend": "openai_responses",
        "alpha_id": alpha_id,
        "model": model,
        "input_refs": {
            "context_digest_id": context_digest.get("context_digest_id"),
            "council_memory_packet_id": council_memory_packet.get("council_memory_packet_id"),
            "rulebook_id": rulebook_id,
            "thesis_id": alpha_obj.get("thesis_id"),
        },
        "previous_response_id": previous_response_id,
        "conversation": conversation,
        "reasoning_boundary": {
            "may_enrich": [
                "council reasoning",
                "associative recall",
                "skeptic reinforcement",
                "research priority refinement",
            ],
            "may_not_override": [
                "rulebook",
                "alpha_ir",
                "qualification_verdict",
                "alpha_asset",
                "capital_decision",
            ],
        },
        "request_payload": request_payload,
    }


def create_council_reasoning_request(
    *,
    alpha_obj: Dict[str, Any],
    council_summary: Dict[str, Any],
    context_digest: Dict[str, Any],
    council_memory_packet: Dict[str, Any],
    model: str = "gpt-5",
    previous_response_id: str | None = None,
    conversation: str | None = None,
) -> Path:
    ensure_runtime_layout()
    obj = build_council_reasoning_request(
        alpha_obj=alpha_obj,
        council_summary=council_summary,
        context_digest=context_digest,
        council_memory_packet=council_memory_packet,
        model=model,
        previous_response_id=previous_response_id,
        conversation=conversation,
    )
    return _write_sidecar_object(REQUEST_DIR, obj["council_reasoning_request_id"], obj["status"], obj)


def load_council_reasoning_request(request_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(REQUEST_DIR, request_id)
    if not path.exists():
        raise FileNotFoundError(f"Council reasoning request not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _latest_sidecar_for_alpha(base: Path, alpha_id: str) -> Dict[str, Any] | None:
    _ensure_layout(base)
    matches = []
    for path in (base / "objects").glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("alpha_id") != alpha_id:
            continue
        matches.append(payload)
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return matches[0]


def build_council_reasoning_response(
    *,
    request_obj: Dict[str, Any],
    raw_result: Dict[str, Any],
) -> Dict[str, Any]:
    alpha_id = request_obj.get("alpha_id")
    output = raw_result.get("structured_output", {})
    note_count = len(output.get("thesis_refinement_notes", []))
    link_count = len(output.get("new_ecology_links", []))
    skeptic_count = len(output.get("skeptic_reinforcements", []))
    priority_count = len(output.get("research_priority_adjustments", []))
    response_id = raw_result.get("response_id") or f"synthetic-response-{_now_tag()}"
    council_response_id = f"council-reasoning-response-{alpha_id}-{_now_tag()}"
    return {
        "council_reasoning_response_id": council_response_id,
        "created_at": _now_iso(),
        "status": "imported",
        "backend": "openai_responses",
        "alpha_id": alpha_id,
        "model": raw_result.get("model") or request_obj.get("model"),
        "request_ref": request_obj.get("council_reasoning_request_id"),
        "response_id": response_id,
        "previous_response_id": raw_result.get("previous_response_id") or request_obj.get("previous_response_id"),
        "conversation": raw_result.get("conversation") or request_obj.get("conversation"),
        "usage": raw_result.get("usage", {}),
        "reasoning_boundary": {
            "accepted_as": "advisory_sidecar",
            "cannot_override": request_obj.get("reasoning_boundary", {}).get("may_not_override", []),
        },
        "structured_output": output,
        "output_text": raw_result.get("output_text", ""),
        "council_reasoning_digest": {
            "thesis_refinement_note_count": note_count,
            "ecology_link_count": link_count,
            "skeptic_reinforcement_count": skeptic_count,
            "research_priority_adjustment_count": priority_count,
            "headline": (
                output.get("thesis_refinement_notes", [{}])[0].get("summary")
                if output.get("thesis_refinement_notes")
                else "No thesis refinement notes returned."
            ),
        },
    }


def create_council_reasoning_response(
    *,
    request_id: str,
    raw_result: Dict[str, Any],
) -> Path:
    ensure_runtime_layout()
    request_obj = load_council_reasoning_request(request_id)
    obj = build_council_reasoning_response(request_obj=request_obj, raw_result=raw_result)
    return _write_sidecar_object(RESPONSE_DIR, obj["council_reasoning_response_id"], obj["status"], obj)


def load_council_reasoning_response(response_id: str) -> Dict[str, Any]:
    ensure_runtime_layout()
    path = _object_path(RESPONSE_DIR, response_id)
    if not path.exists():
        raise FileNotFoundError(f"Council reasoning response not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def latest_council_reasoning_response_for_alpha(alpha_id: str) -> Dict[str, Any] | None:
    ensure_runtime_layout()
    return _latest_sidecar_for_alpha(RESPONSE_DIR, alpha_id)
