#!/usr/bin/env python3
"""Run the first-chain demo and print the resulting summary path."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market.first_chain_demo import run_demo


if __name__ == "__main__":
    print(run_demo())
