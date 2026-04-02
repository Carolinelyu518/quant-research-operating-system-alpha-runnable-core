#!/usr/bin/env python3
"""Emit a markdown catalog summary across all alpha lines."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from market.alpha_catalog_runtime import write_alpha_catalog_summary


def main() -> None:
    path = write_alpha_catalog_summary()
    print(json.dumps({"alpha_catalog_summary": str(path)}, indent=2))


if __name__ == "__main__":
    main()
