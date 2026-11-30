#!/usr/bin/env python3
"""Atalho local para a CLI Dual-Mode `analytics-agent-warmup`."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from data_products.harness.warmup import main  # noqa: E402  (sys.path ajustado acima)

if __name__ == "__main__":
    raise SystemExit(main())
