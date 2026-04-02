#!/usr/bin/env python3
"""Minimal OpenAI Responses API caller for council reasoning sidecars."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List
from urllib import error, request

from market.council_reasoning_result_importer import import_council_reasoning_result
from market.local_env_runtime import load_local_env
from market.openai_responses_runtime import load_council_reasoning_request


RESPONSES_API_URL = "https://api.openai.com/v1/responses"
ROOT = Path(__file__).resolve().parents[1]


class OpenAIResponsesError(RuntimeError):
    pass


def _extract_output_text(raw_response: Dict[str, Any]) -> str:
    chunks: List[str] = []
    for item in raw_response.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            content_type = content.get("type")
            if content_type in {"output_text", "text"} and content.get("text"):
                chunks.append(content["text"])
    if chunks:
        return "\n".join(chunks).strip()
    if raw_response.get("output_text"):
        return str(raw_response["output_text"]).strip()
    return ""


def _normalize_api_response(raw_response: Dict[str, Any]) -> Dict[str, Any]:
    output_text = _extract_output_text(raw_response)
    structured_output: Dict[str, Any] = {}
    if output_text:
        try:
            structured_output = json.loads(output_text)
        except json.JSONDecodeError:
            structured_output = {}
    usage = raw_response.get("usage", {}) or {}
    return {
        "backend": "openai_responses",
        "response_id": raw_response.get("id"),
        "previous_response_id": raw_response.get("previous_response_id"),
        "conversation": raw_response.get("conversation"),
        "model": raw_response.get("model"),
        "output_text": output_text,
        "structured_output": structured_output,
        "usage": usage,
        "raw_status": raw_response.get("status"),
        "raw_incomplete_details": raw_response.get("incomplete_details"),
    }


def send_council_reasoning_request(
    request_id: str,
    *,
    api_key: str | None = None,
) -> Dict[str, Any]:
    request_obj = load_council_reasoning_request(request_id)
    load_local_env(ROOT)
    api_key = api_key or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise OpenAIResponsesError("OPENAI_API_KEY is missing.")

    payload_bytes = json.dumps(request_obj["request_payload"]).encode("utf-8")
    req = request.Request(
        RESPONSES_API_URL,
        data=payload_bytes,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req) as resp:
            raw_response = json.loads(resp.read().decode("utf-8"))
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise OpenAIResponsesError(f"Responses API HTTP {exc.code}: {body}") from exc
    except error.URLError as exc:
        raise OpenAIResponsesError(f"Responses API network error: {exc}") from exc

    return _normalize_api_response(raw_response)


def send_and_import_council_reasoning_request(
    request_id: str,
    *,
    api_key: str | None = None,
) -> Path:
    normalized_result = send_council_reasoning_request(request_id, api_key=api_key)
    temp_path = Path("/tmp") / f"{request_id}.responses.result.json"
    temp_path.write_text(json.dumps(normalized_result, indent=2), encoding="utf-8")
    return import_council_reasoning_result(request_id, temp_path)
