#!/usr/bin/env python3
"""Replay Baba Bench Hard v1 responses in a local Baba Is You installation."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from biy_hard50.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["replay", *sys.argv[1:]]))
