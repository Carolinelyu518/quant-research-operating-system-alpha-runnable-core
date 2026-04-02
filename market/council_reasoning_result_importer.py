#!/usr/bin/env python3
"""Import a normalized OpenAI Responses result into a council reasoning response sidecar."""

from __future__ import annotations

import json
from pathlib import Path

from market.openai_responses_runtime import create_council_reasoning_response


def import_council_reasoning_result(
    request_id: str,
    result_path: Path,
) -> Path:
    raw_result = json.loads(result_path.read_text(encoding="utf-8"))
    return create_council_reasoning_response(
        request_id=request_id,
        raw_result=raw_result,
    )
