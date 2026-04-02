#!/usr/bin/env python3
"""Small local env loader for the public release.

This avoids adding a dotenv dependency while still making `.env.local`
explicitly supported in CLI and runtime code paths.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict


def _parse_env_file(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_local_env(project_root: Path, *, filename: str = ".env.local") -> Dict[str, str]:
    env_path = project_root / filename
    parsed = _parse_env_file(env_path)
    for key, value in parsed.items():
        os.environ.setdefault(key, value)
    return parsed
