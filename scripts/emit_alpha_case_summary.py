#!/usr/bin/env python3
"""Emit a one-page markdown case summary for one alpha line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market.alpha_case_summary_runtime import write_alpha_case_summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--alpha-id", required=True)
    args = parser.parse_args()

    path = write_alpha_case_summary(args.alpha_id)
    print(json.dumps({"alpha_case_summary": str(path)}, indent=2))


if __name__ == "__main__":
    main()
