#!/usr/bin/env python3
"""Run the top-level V1 market orchestrator."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market.v1_orchestrator_runtime import run_v1_orchestrator


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the market V1 orchestrator.")
    parser.add_argument("--alpha-id", required=True)
    parser.add_argument("--mode", choices=["auto", "bootstrap", "autoloop"], default="auto")
    parser.add_argument("--reasoning-backend", choices=["auto", "local", "openai_responses"], default="auto")
    parser.add_argument("--responses-model", default="gpt-5")
    parser.add_argument("--autoloop-cycles", type=int, default=1)
    parser.add_argument("--require-human-approval", action="store_true")
    args = parser.parse_args()

    print(
        run_v1_orchestrator(
            alpha_id=args.alpha_id,
            mode=args.mode,
            reasoning_backend=args.reasoning_backend,
            responses_model=args.responses_model,
            autoloop_cycles=args.autoloop_cycles,
            require_human_approval=args.require_human_approval,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
