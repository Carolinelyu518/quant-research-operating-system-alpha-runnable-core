#!/usr/bin/env python3
"""Approve or reject a human review checkpoint."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market.human_review_checkpoint_runtime import review_human_review_checkpoint


def main() -> int:
    parser = argparse.ArgumentParser(description="Approve or reject a human review checkpoint.")
    parser.add_argument("--checkpoint-id", required=True)
    parser.add_argument("--decision", required=True, choices=["approve", "reject"])
    parser.add_argument("--reviewer", default="human")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    print(review_human_review_checkpoint(args.checkpoint_id, decision=args.decision, reviewer=args.reviewer, note=args.note))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
