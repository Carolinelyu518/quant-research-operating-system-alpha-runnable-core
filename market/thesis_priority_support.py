#!/usr/bin/env python3
"""Shared helpers for thesis-priority-aware runtimes."""

from __future__ import annotations

from typing import Any, Dict

from market.alpha_ir_runtime import load_alpha_ir
from market.thesis_priority_state_runtime import latest_thesis_priority_state_for_market


def priority_state_entry_for_alpha(alpha_id: str) -> Dict[str, Any] | None:
    try:
        alpha = load_alpha_ir(alpha_id)
    except FileNotFoundError:
        return None

    market = alpha.get("context", {}).get("market")
    thesis_id = alpha.get("thesis_id")
    if not market or not thesis_id:
        return None

    state = latest_thesis_priority_state_for_market(market)
    if not state:
        return None

    for entry in state.get("entries", []):
        if entry.get("thesis_id") == thesis_id:
            return {
                **entry,
                "thesis_priority_state_id": state.get("thesis_priority_state_id"),
            }
    return None
